/*
 * The fault log and the start log: what the machine observed when it stopped,
 * and the start counter and accepted baselines that time and judge it, kept in
 * flash sectors of their own behind the non-volatile store (nv_store.h).
 *
 * Both are append-only logs of 32-byte entries over two 128 Kbyte sectors, 4096
 * entries to a sector. A sector is appended to from its start; when it is full
 * the log moves to its other sector, and when that fills too the older sector is
 * erased, only with load power released, started and polled over later passes so
 * that the control step never waits, and an entry due meanwhile is held and
 * written when the erase ends. No read, program or further erase is made on the
 * store while an erase runs.
 *
 * An entry is one flash word: its type, layout version and check value, its kind
 * and the fields below. The fault log holds fault and acknowledgement entries,
 * the start log one entry for each start and one for each switch-on that passed
 * its checks, holding the baseline it accepted. An entry is never rewritten: one
 * whose write was cut off is skipped, and it is never read as an entry or as the
 * absence of one.
 *
 * The start log's last accepted baseline is kept through the erase of the sector
 * that holds it: when the log moves to a freshly erased sector the baseline is
 * carried into it as that sector's first entry, with its own start number and
 * milliamps and marked carried, so that the older sector can be erased whatever
 * it held.
 *
 * What the control logic calls is the hw_fault_* functions of hw_interface.h,
 * implemented here for every build; the one thing a build adds is to call
 * fault_log_start() once as the machine starts. Entries are held by the writers
 * and programmed only by hw_fault_service, at a pass whose state allows it.
 */
#ifndef FAULT_LOG_H
#define FAULT_LOG_H

#include <stdint.h>

#include "nv_store.h"

/* The entries a sector holds. */
#define FAULT_LOG_SLOTS (NV_STORE_SECTOR_BYTES / NV_STORE_WORD_BYTES)

/* The sectors of a log. */
#define FAULT_LOG_SECTORS 2u

/*
 * Entries each log holds for an erase in progress or one waiting for load power to
 * be released. What can fall due in one such stretch, from the callers of the
 * writers: the fault log takes one record for each entry into a condition, so the
 * longest chain of one switch-on is a draw found in service and the welded-or-bypass
 * judgement that follows it, then the acknowledgement of the latch leaf, then the one
 * record a following press of the power key can add: four. The start log takes this
 * start's own entry and the baseline of a passing switch-on: two, within the same
 * four. Beyond a chain the count is not bounded by the code: each further press of
 * the power key begins another switch-on that can record again, and an erase lasts
 * seconds. A newer baseline replaces one still held, so the baseline that stands is
 * never the one dropped. Any other entry past the bound is dropped, and the next one
 * that falls due says so in its flags (FAULT_LOG_FLAG_ENTRIES_DROPPED), so the gap is
 * shown and not silent.
 */
#define FAULT_LOG_HELD_MAX 4u

/* An entry's layout, in bytes from its start. */
#define FAULT_LOG_AT_TYPE 0u
#define FAULT_LOG_AT_VERSION 4u
#define FAULT_LOG_AT_KIND 5u
#define FAULT_LOG_AT_CONDITION 6u
#define FAULT_LOG_AT_FLAGS 7u
#define FAULT_LOG_AT_SEQUENCE 8u
#define FAULT_LOG_AT_START 12u
#define FAULT_LOG_AT_SECONDS 16u
#define FAULT_LOG_AT_MEASURED 20u
#define FAULT_LOG_AT_BASELINE 24u
#define FAULT_LOG_AT_CHECK 28u

#define FAULT_LOG_TYPE 0x474F4C46u /* "FLOG", read as a little-endian word */
#define FAULT_LOG_LAYOUT_VERSION 1u

/* The kinds of entry; the first two are the fault log's, the others the start log's. */
#define FAULT_LOG_KIND_FAULT 1u
#define FAULT_LOG_KIND_ACKNOWLEDGEMENT 2u
#define FAULT_LOG_KIND_START 3u
#define FAULT_LOG_KIND_BASELINE 4u

/* The flags byte: where it was found, whether load power was commanded, and the
 * calibration state in two bits. */
#define FAULT_LOG_FLAG_IN_SERVICE 0x01u
#define FAULT_LOG_FLAG_LOAD_POWER 0x02u
#define FAULT_LOG_FLAG_CALIBRATION_SHIFT 2u
#define FAULT_LOG_FLAG_CALIBRATION_MASK 0x03u
/* A baseline entry carried forward from the sector before, as the first entry of a
 * sector the start log has moved to. */
#define FAULT_LOG_FLAG_CARRIED 0x10u
/* An entry held for an erase was dropped for want of room in the queue before this
 * one was written. */
#define FAULT_LOG_FLAG_ENTRIES_DROPPED 0x20u

/*
 * Read both logs as the machine comes up: find where each is to be appended and
 * which of its sectors needs erasing, take this start's number as one more than
 * the highest in any verifying entry of either log, and hold this start's own
 * start-log entry to be written with every load commanded off. Run once at every
 * start, after the store is readable. Reads the flash and writes none of it.
 */
void fault_log_start(void);

#endif /* FAULT_LOG_H */
