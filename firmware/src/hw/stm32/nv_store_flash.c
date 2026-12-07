/*
 * The non-volatile store behind the hardware seam, on the target: the flash
 * sector the linker script holds back from the image, in the bank that holds no
 * part of it (boards/stm32h743vit6_image_in_bank1.ld). Erasing it stalls only
 * that bank, so the control step and its interrupts keep running while it is
 * erased.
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

/* Bank 2 starts at the second megabyte, in sectors of 128 Kbyte. */
#define BANK2_BASE 0x08100000u
#define SECTOR_BYTES 0x20000u

static uint32_t store_base(void)
{
    return (uint32_t)(uintptr_t)__calibration_store_start;
}

static uint32_t store_bytes(void)
{
    return (uint32_t)((uintptr_t)__calibration_store_end - (uintptr_t)__calibration_store_start);
}

static bool in_store(uint32_t offset, size_t length)
{
    return offset <= store_bytes() && length <= (size_t)(store_bytes() - offset);
}

/* The error flags of bank 2 that a program or erase leaves. */
#define BANK2_ERRORS                                                                               \
    (FLASH_SR_WRPERR | FLASH_SR_PGSERR | FLASH_SR_STRBERR | FLASH_SR_INCERR | FLASH_SR_OPERR |     \
     FLASH_SR_RDPERR | FLASH_SR_RDSERR | FLASH_SR_SNECCERR | FLASH_SR_DBECCERR | FLASH_SR_CRCRDERR)

bool nv_store_erase(void)
{
    FLASH_EraseInitTypeDef erase = { 0 };
    uint32_t sector_error = 0u;

    erase.TypeErase = FLASH_TYPEERASE_SECTORS;
    erase.Banks = FLASH_BANK_2;
    erase.Sector = (store_base() - BANK2_BASE) / SECTOR_BYTES;
    erase.NbSectors = 1u;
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

bool nv_store_program(uint32_t offset, const uint8_t *data, size_t length)
{
    /* The vendor's program call takes a flash word from a word-aligned buffer. */
    uint32_t word[NV_STORE_WORD_BYTES / sizeof(uint32_t)];

    if (!in_store(offset, length) || offset % NV_STORE_WORD_BYTES != 0u ||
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
        programmed = HAL_FLASH_Program(FLASH_TYPEPROGRAM_FLASHWORD, store_base() + offset + at,
                                       (uint32_t)(uintptr_t)word) == HAL_OK;
    }
    (void)HAL_FLASH_Lock();
    return programmed;
}

bool nv_store_read(uint32_t offset, uint8_t *data, size_t length)
{
    if (!in_store(offset, length)) {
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
    const volatile uint8_t *from = (const volatile uint8_t *)(uintptr_t)(store_base() + offset);
    for (size_t i = 0u; i < length; i++) {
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
