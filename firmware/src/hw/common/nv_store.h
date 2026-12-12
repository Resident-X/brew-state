/*
 * The non-volatile store behind the hardware seam.
 *
 * Three erasable regions, each read and written by offset from its start: the
 * mains calibration record's sector, the fault log's two sectors and the start
 * log's two sectors, all in the flash bank the image does not occupy. Each build
 * implements them over what it has: flash sectors held back from the image on the
 * target, backing arrays that a simulated restart keeps on the host. What is kept
 * in a region, and how a record is laid out and verified, is the business of the
 * code that uses it, not of the store.
 *
 * Erasing a flash sector stalls every read of its bank until it ends, which takes
 * up to seconds. A log's sector is therefore erased by starting the erase and
 * polling for its end over later passes, and no read, program or further erase is
 * issued to the store while one runs. The calibration region's erase is the
 * blocking whole-region one the bring-up write uses.
 */
#ifndef NV_STORE_H
#define NV_STORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* The unit a program operation writes at once, and the alignment it needs. */
#define NV_STORE_WORD_BYTES 32u

/* The flash's erase unit, which each region is a whole number of. */
#define NV_STORE_SECTOR_BYTES 0x20000u

typedef enum {
    NV_STORE_CALIBRATION = 0, /* one sector: the mains calibration record */
    NV_STORE_FAULT_LOG,       /* two sectors: the fault and acknowledgement records */
    NV_STORE_START_LOG,       /* two sectors: the start numbers and accepted baselines */
    NV_STORE_REGION_COUNT
} nv_store_region_t;

/* Erase the whole region, leaving every byte at 0xFF, and wait for it. False when
 * it did not complete or the region is not one of the above. */
bool nv_store_erase(nv_store_region_t region);

/*
 * Start erasing one sector of a region, numbered from the region's start, and
 * return without waiting. False, starting nothing, when the sector is not one of
 * the region's, an erase is already running, or the erase could not be started.
 */
bool nv_store_erase_start(nv_store_region_t region, uint32_t sector);

typedef enum {
    NV_STORE_ERASE_IDLE = 0, /* none was started, or its end has been reported */
    NV_STORE_ERASE_RUNNING,
    NV_STORE_ERASE_DONE,     /* ended with the sector erased; reported once */
    NV_STORE_ERASE_FAILED    /* ended with the sector not erased; reported once */
} nv_store_erase_state_t;

/* Where the erase started last stands. The end of an erase is reported by the
 * first poll after it, and the poll after that finds the store idle. */
nv_store_erase_state_t nv_store_erase_poll(void);

/*
 * Write `length` bytes at `offset`, both a whole number of store words, into a
 * part of the region erased since it was last written. False when the write did
 * not complete or the arguments are not whole words inside the region.
 */
bool nv_store_program(nv_store_region_t region, uint32_t offset, const uint8_t *data,
                      size_t length);

/*
 * Read `length` bytes from `offset`. False when the read raised an error -- the
 * target's flash reports a partly programmed word that way rather than returning
 * its contents -- or the range is not inside the region; what is left in `data`
 * is then not to be used.
 */
bool nv_store_read(nv_store_region_t region, uint32_t offset, uint8_t *data, size_t length);

#endif /* NV_STORE_H */
