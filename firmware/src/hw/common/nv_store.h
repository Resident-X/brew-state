/*
 * The non-volatile store behind the hardware seam.
 *
 * One erasable region, read and written by offset from its start. Each build
 * implements it over what it has: a flash sector held back from the image on
 * the target, a backing array that a simulated restart keeps on the host. What
 * is kept in it, and how a record is laid out and verified, is the business of
 * the code that uses it, not of the store.
 */
#ifndef NV_STORE_H
#define NV_STORE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* The unit a program operation writes at once, and the alignment it needs. */
#define NV_STORE_WORD_BYTES 32u

/* Erase the whole store, leaving every byte at 0xFF. False when it did not complete. */
bool nv_store_erase(void);

/*
 * Write `length` bytes at `offset`, both a whole number of store words, into a
 * part of the store erased since it was last written. False when the write did
 * not complete or the arguments are not whole words inside the store.
 */
bool nv_store_program(uint32_t offset, const uint8_t *data, size_t length);

/*
 * Read `length` bytes from `offset`. False when the read raised an error -- the
 * target's flash reports a partly programmed word that way rather than returning
 * its contents -- or the range is not inside the store; what is left in `data`
 * is then not to be used.
 */
bool nv_store_read(uint32_t offset, uint8_t *data, size_t length);

#endif /* NV_STORE_H */
