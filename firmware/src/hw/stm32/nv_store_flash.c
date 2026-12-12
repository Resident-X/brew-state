/*
 * The non-volatile store behind the hardware seam, on the target: the flash
 * sectors the linker script holds back from the image, in the bank that holds no
 * part of it (boards/stm32h743vit6_image_in_bank1.ld). Erasing one stalls only
 * that bank, so the control step and its interrupts keep running while it is
 * erased -- provided nothing reads or programs the bank meanwhile, which a read
 * would stall for the whole erase; the store therefore refuses any access to
 * the bank from the start of an erase to its reported end.
 *
 * The part's flash keeps an error-correcting code over each 256-bit flash word.
 * A word whose programming was cut off part-way reads back as a double error:
 * the flash raises a bus error on the read and sets the bank's double-error
 * flag rather than returning the word. The store reads with data bus errors
 * ignored and the flag checked after, so such a word is reported as a failed
 * read rather than taking the machine into its fault handler.
 */
#include "nv_store.h"

#include <stdint.h>
#include <string.h>

#include "stm32h7xx_hal.h"

extern const uint8_t __calibration_store_start[];
extern const uint8_t __calibration_store_end[];
extern const uint8_t __fault_log_start[];
extern const uint8_t __fault_log_end[];
extern const uint8_t __start_log_start[];
extern const uint8_t __start_log_end[];

/* Bank 2 starts at the second megabyte, in sectors of 128 Kbyte. */
#define BANK2_BASE 0x08100000u
#define SECTOR_BYTES NV_STORE_SECTOR_BYTES

static uint32_t store_base(nv_store_region_t region)
{
    switch (region) {
    case NV_STORE_CALIBRATION:
        return (uint32_t)(uintptr_t)__calibration_store_start;
    case NV_STORE_FAULT_LOG:
        return (uint32_t)(uintptr_t)__fault_log_start;
    case NV_STORE_START_LOG:
        return (uint32_t)(uintptr_t)__start_log_start;
    default:
        return 0u;
    }
}

static uint32_t store_bytes(nv_store_region_t region)
{
    switch (region) {
    case NV_STORE_CALIBRATION:
        return (uint32_t)((uintptr_t)__calibration_store_end -
                          (uintptr_t)__calibration_store_start);
    case NV_STORE_FAULT_LOG:
        return (uint32_t)((uintptr_t)__fault_log_end - (uintptr_t)__fault_log_start);
    case NV_STORE_START_LOG:
        return (uint32_t)((uintptr_t)__start_log_end - (uintptr_t)__start_log_start);
    default:
        return 0u;
    }
}

static bool in_store(nv_store_region_t region, uint32_t offset, size_t length)
{
    const uint32_t bytes = store_bytes(region);

    return bytes != 0u && offset <= bytes && length <= (size_t)(bytes - offset);
}

/* The error flags of bank 2 that a program or erase leaves. */
#define BANK2_ERRORS                                                                               \
    (FLASH_SR_WRPERR | FLASH_SR_PGSERR | FLASH_SR_STRBERR | FLASH_SR_INCERR | FLASH_SR_OPERR |     \
     FLASH_SR_RDPERR | FLASH_SR_RDSERR | FLASH_SR_SNECCERR | FLASH_SR_DBECCERR | FLASH_SR_CRCRDERR)

/* Whether an erase started by nv_store_erase_start has not been reported yet; the
 * flash stays unlocked until it has. */
static bool erase_started;

bool nv_store_erase(nv_store_region_t region)
{
    FLASH_EraseInitTypeDef erase = { 0 };
    uint32_t sector_error = 0u;

    if (store_bytes(region) == 0u || erase_started) {
        return false;
    }
    erase.TypeErase = FLASH_TYPEERASE_SECTORS;
    erase.Banks = FLASH_BANK_2;
    erase.Sector = (store_base(region) - BANK2_BASE) / SECTOR_BYTES;
    erase.NbSectors = store_bytes(region) / SECTOR_BYTES;
    erase.VoltageRange = FLASH_VOLTAGE_RANGE_3;

    if (HAL_FLASH_Unlock() != HAL_OK) {
        return false;
    }
    FLASH->CCR2 = BANK2_ERRORS;
    const bool erased = HAL_FLASHEx_Erase(&erase, &sector_error) == HAL_OK &&
                        sector_error == 0xFFFFFFFFu;
    (void)HAL_FLASH_Lock();
    return erased;
}

bool nv_store_erase_start(nv_store_region_t region, uint32_t sector)
{
    if (erase_started || store_bytes(region) == 0u ||
        (size_t)(sector + 1u) * SECTOR_BYTES > store_bytes(region)) {
        return false;
    }
    /* No operation of the bank is under way: starting an erase over one would
     * corrupt it, and waiting for it would stall the control step. The caller
     * asks again at its next pass. */
    if ((FLASH->SR2 & (FLASH_SR_BSY | FLASH_SR_QW)) != 0u) {
        return false;
    }
    if (HAL_FLASH_Unlock() != HAL_OK) {
        return false;
    }
    FLASH->CCR2 = BANK2_ERRORS;
    /* Sets the sector erase, the sector and the start, and returns: the erase
     * runs in the flash while the core goes on. */
    FLASH_Erase_Sector((store_base(region) - BANK2_BASE) / SECTOR_BYTES + sector, FLASH_BANK_2,
                       FLASH_VOLTAGE_RANGE_3);
    erase_started = true;
    return true;
}

nv_store_erase_state_t nv_store_erase_poll(void)
{
    if (!erase_started) {
        return NV_STORE_ERASE_IDLE;
    }
    if ((FLASH->SR2 & (FLASH_SR_BSY | FLASH_SR_QW)) != 0u) {
        return NV_STORE_ERASE_RUNNING;
    }
    const bool failed = (FLASH->SR2 & BANK2_ERRORS) != 0u;

    FLASH->CR2 &= ~(FLASH_CR_SER | FLASH_CR_SNB | FLASH_CR_START);
    FLASH->CCR2 = BANK2_ERRORS | FLASH_CCR_CLR_EOP;
    (void)HAL_FLASH_Lock();
    erase_started = false;
    return failed ? NV_STORE_ERASE_FAILED : NV_STORE_ERASE_DONE;
}

bool nv_store_program(nv_store_region_t region, uint32_t offset, const uint8_t *data, size_t length)
{
    /* The vendor's program call takes a flash word from a word-aligned buffer. */
    uint32_t word[NV_STORE_WORD_BYTES / sizeof(uint32_t)];

    if (erase_started || !in_store(region, offset, length) || offset % NV_STORE_WORD_BYTES != 0u ||
        length % NV_STORE_WORD_BYTES != 0u) {
        return false;
    }
    if (HAL_FLASH_Unlock() != HAL_OK) {
        return false;
    }
    FLASH->CCR2 = BANK2_ERRORS;

    bool programmed = true;
    for (size_t at = 0u; at < length && programmed; at += NV_STORE_WORD_BYTES) {
        memcpy(word, &data[at], NV_STORE_WORD_BYTES);
        programmed = HAL_FLASH_Program(FLASH_TYPEPROGRAM_FLASHWORD,
                                       store_base(region) + offset + at,
                                       (uint32_t)(uintptr_t)word) == HAL_OK;
    }
    (void)HAL_FLASH_Lock();
    return programmed;
}

bool nv_store_read(nv_store_region_t region, uint32_t offset, uint8_t *data, size_t length)
{
    if (erase_started || !in_store(region, offset, length)) {
        return false;
    }

    /* With faults masked, a data bus error is ignored rather than taken. The
     * mask is put back as the caller had it, so a caller that already masks
     * faults is not unmasked by the read. */
    const uint32_t configuration = SCB->CCR;
    const uint32_t fault_mask = __get_FAULTMASK();
    __set_FAULTMASK(1u);
    SCB->CCR = configuration | SCB_CCR_BFHFNMIGN_Msk;
    __DSB();
    __ISB();
    /* A word at a time where the range allows, which keeps the time faults are
     * masked for short: a double error is raised by any access to the flash word
     * that holds it, whatever the access's width. */
    const uintptr_t from_address = (uintptr_t)(store_base(region) + offset);
    size_t i = 0u;

    if (from_address % sizeof(uint32_t) == 0u) {
        const volatile uint32_t *from_words = (const volatile uint32_t *)from_address;

        for (; i + sizeof(uint32_t) <= length; i += sizeof(uint32_t)) {
            const uint32_t word = from_words[i / sizeof(uint32_t)];

            memcpy(&data[i], &word, sizeof word);
        }
    }
    const volatile uint8_t *from = (const volatile uint8_t *)from_address;
    for (; i < length; i++) {
        data[i] = from[i];
    }
    __DSB();
    SCB->CCR = configuration;
    __DSB();
    __ISB();
    __set_FAULTMASK(fault_mask);

    /* The flag stands until cleared, so it is read and then cleared here, and
     * a double error on any word of this read is this read's. */
    const bool failed = (FLASH->SR2 & FLASH_SR_DBECCERR) != 0u;
    FLASH->CCR2 = FLASH_CCR_CLR_DBECCERR;
    return !failed;
}
