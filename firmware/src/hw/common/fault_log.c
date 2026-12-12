#include "fault_log.h"

#include <stdbool.h>
#include <string.h>

#include "hw_interface.h"
#include "mains_calibration.h"
#include "nv_store.h"

#define LOG_COUNT 2u
/* The slots a start reads in one call of the store. */
#define FAULT_LOG_SCAN_CHUNK_SLOTS 8u
#define FAULT 0u
#define START 1u

typedef struct {
    uint8_t kind;
    uint8_t condition;
    uint8_t flags;
    uint32_t start;
    uint32_t seconds;
    int32_t measured;
    int32_t baseline;
} entry_t;

typedef enum { SLOT_BLANK = 0, SLOT_UNVERIFIED, SLOT_VERIFIED } slot_state_t;

typedef struct {
    slot_state_t state;
    uint32_t sequence;
    entry_t entry;
} slot_t;

typedef enum { SECTOR_BLANK = 0, SECTOR_PREFIX, SECTOR_FULL, SECTOR_DEBRIS } sector_kind_t;

typedef struct {
    sector_kind_t kind;
    uint32_t occupied;
    bool verified_any;
    uint32_t max_sequence;
    bool start_any;
    uint32_t max_start;
    bool baseline_any;
    entry_t baseline;
    bool last_any;
    slot_t last;
} sector_scan_t;

typedef struct {
    nv_store_region_t region;
    uint32_t current;
    uint32_t head;
    /* The other sector holds nothing: the log moves to it when this one is full. */
    bool older_blank;
    /* The other sector is to be erased before any write whatever this one holds,
     * as a start found it partly erased. */
    bool older_stale;
    bool erasing;
    uint32_t next_sequence;
    entry_t held[FAULT_LOG_HELD_MAX];
    uint32_t held_count;
    /* An entry was dropped for want of room in the queue: the next one held says so. */
    bool dropped;
    /* What the log held when it was read and has been given since. */
    bool newest_present;
    bool newest_verifies;
    entry_t newest;
    /* The newest accepted baseline: the whole entry, so that it can be carried
     * forward, and whether the sector appended to holds it. */
    bool baseline_present;
    bool baseline_in_current;
    entry_t baseline;
} log_t;

static log_t logs[LOG_COUNT];
static uint32_t start_number;
static uint64_t elapsed_millis;
static uint32_t last_millis;

static void put_word(uint8_t *at, uint32_t value)
{
    at[0] = (uint8_t)(value & 0xFFu);
    at[1] = (uint8_t)((value >> 8) & 0xFFu);
    at[2] = (uint8_t)((value >> 16) & 0xFFu);
    at[3] = (uint8_t)((value >> 24) & 0xFFu);
}

static uint32_t get_word(const uint8_t *at)
{
    return (uint32_t)at[0] | ((uint32_t)at[1] << 8) | ((uint32_t)at[2] << 16) |
           ((uint32_t)at[3] << 24);
}

static bool kind_of_log(uint32_t which, uint8_t kind)
{
    if (which == FAULT) {
        return kind == FAULT_LOG_KIND_FAULT || kind == FAULT_LOG_KIND_ACKNOWLEDGEMENT;
    }
    return kind == FAULT_LOG_KIND_START || kind == FAULT_LOG_KIND_BASELINE;
}

static void encode(const entry_t *entry, uint32_t sequence, uint8_t word[NV_STORE_WORD_BYTES])
{
    put_word(&word[FAULT_LOG_AT_TYPE], FAULT_LOG_TYPE);
    word[FAULT_LOG_AT_VERSION] = (uint8_t)FAULT_LOG_LAYOUT_VERSION;
    word[FAULT_LOG_AT_KIND] = entry->kind;
    word[FAULT_LOG_AT_CONDITION] = entry->condition;
    word[FAULT_LOG_AT_FLAGS] = entry->flags;
    put_word(&word[FAULT_LOG_AT_SEQUENCE], sequence);
    put_word(&word[FAULT_LOG_AT_START], entry->start);
    put_word(&word[FAULT_LOG_AT_SECONDS], entry->seconds);
    put_word(&word[FAULT_LOG_AT_MEASURED], (uint32_t)entry->measured);
    put_word(&word[FAULT_LOG_AT_BASELINE], (uint32_t)entry->baseline);
    put_word(&word[FAULT_LOG_AT_CHECK], mains_record_check_value(word, FAULT_LOG_AT_CHECK));
}

static bool decode(uint32_t which, const uint8_t word[NV_STORE_WORD_BYTES], slot_t *slot)
{
    if (get_word(&word[FAULT_LOG_AT_TYPE]) != FAULT_LOG_TYPE ||
        word[FAULT_LOG_AT_VERSION] != FAULT_LOG_LAYOUT_VERSION ||
        get_word(&word[FAULT_LOG_AT_CHECK]) !=
            mains_record_check_value(word, FAULT_LOG_AT_CHECK) ||
        !kind_of_log(which, word[FAULT_LOG_AT_KIND])) {
        return false;
    }
    slot->sequence = get_word(&word[FAULT_LOG_AT_SEQUENCE]);
    slot->entry.kind = word[FAULT_LOG_AT_KIND];
    slot->entry.condition = word[FAULT_LOG_AT_CONDITION];
    slot->entry.flags = word[FAULT_LOG_AT_FLAGS];
    slot->entry.start = get_word(&word[FAULT_LOG_AT_START]);
    slot->entry.seconds = get_word(&word[FAULT_LOG_AT_SECONDS]);
    slot->entry.measured = (int32_t)get_word(&word[FAULT_LOG_AT_MEASURED]);
    slot->entry.baseline = (int32_t)get_word(&word[FAULT_LOG_AT_BASELINE]);
    return true;
}

/* A word of memory in whatever byte order the core has, for a test that every
 * bit is set, which does not care which. */
static uint32_t raw_word(const uint8_t *at)
{
    uint32_t word;

    memcpy(&word, at, sizeof word);
    return word;
}

static bool all_erased(const uint8_t *word)
{
    uint32_t anded = 0xFFFFFFFFu;

    /* Every word of the slot at once: the reads that follow a start scans are the
     * long part of coming up, and a slot is blank more often than not. */
    for (size_t i = 0u; i < NV_STORE_WORD_BYTES; i += sizeof(uint32_t)) {
        anded &= raw_word(&word[i]);
    }
    return anded == 0xFFFFFFFFu;
}

static bool chunk_all_erased(const uint8_t *chunk)
{
    uint32_t anded = 0xFFFFFFFFu;

    for (size_t i = 0u; i < FAULT_LOG_SCAN_CHUNK_SLOTS * NV_STORE_WORD_BYTES; i += sizeof(uint32_t)) {
        anded &= raw_word(&chunk[i]);
    }
    return anded == 0xFFFFFFFFu;
}

/* What a word read from a slot is: erased, an entry that verifies, or neither. */
static slot_t classify(uint32_t which, const uint8_t word[NV_STORE_WORD_BYTES])
{
    slot_t slot = { SLOT_UNVERIFIED, 0u, { 0u, 0u, 0u, 0u, 0u, 0, 0 } };

    if (all_erased(word)) {
        slot.state = SLOT_BLANK;
    } else if (decode(which, word, &slot)) {
        slot.state = SLOT_VERIFIED;
    }
    return slot;
}

static slot_t read_slot(uint32_t which, uint32_t sector, uint32_t slot_index)
{
    uint8_t word[NV_STORE_WORD_BYTES];
    const slot_t unread = { SLOT_UNVERIFIED, 0u, { 0u, 0u, 0u, 0u, 0u, 0, 0 } };

    if (!nv_store_read(logs[which].region,
                     sector * NV_STORE_SECTOR_BYTES + slot_index * NV_STORE_WORD_BYTES, word,
                     sizeof word)) {
        return unread;
    }
    return classify(which, word);
}

/* Read a whole sector: how much of it is entries, whether they run from its
 * start with nothing erased between, and the figures its verifying entries hold. */
static sector_scan_t scan_sector(uint32_t which, uint32_t sector)
{
    sector_scan_t scan;
    bool blank_seen = false;
    bool prefix = true;

    memset(&scan, 0, sizeof scan);
    uint8_t chunk[FAULT_LOG_SCAN_CHUNK_SLOTS * NV_STORE_WORD_BYTES];
    bool chunk_read = false;

    for (uint32_t i = 0u; i < FAULT_LOG_SLOTS; i++) {
        /* The slots are read a chunk at a time, each read masking faults for as
         * long as it lasts; a chunk that reads as an error is read again slot by
         * slot, so that the error is found in the slot it belongs to. */
        if (i % FAULT_LOG_SCAN_CHUNK_SLOTS == 0u) {
            chunk_read = nv_store_read(logs[which].region,
                                       sector * NV_STORE_SECTOR_BYTES + i * NV_STORE_WORD_BYTES,
                                       chunk, sizeof chunk);
            if (chunk_read && chunk_all_erased(chunk)) {
                /* A chunk with nothing in it, which is most of a log's sectors. */
                blank_seen = true;
                i += FAULT_LOG_SCAN_CHUNK_SLOTS - 1u;
                continue;
            }
        }
        const slot_t slot = chunk_read
                                ? classify(which,
                                           &chunk[(i % FAULT_LOG_SCAN_CHUNK_SLOTS) *
                                                  NV_STORE_WORD_BYTES])
                                : read_slot(which, sector, i);

        if (slot.state == SLOT_BLANK) {
            blank_seen = true;
            continue;
        }
        if (blank_seen) {
            prefix = false;
        }
        scan.occupied++;
        scan.last_any = true;
        scan.last = slot;
        if (slot.state != SLOT_VERIFIED) {
            continue;
        }
        if (!scan.verified_any || slot.sequence > scan.max_sequence) {
            scan.max_sequence = slot.sequence;
        }
        scan.verified_any = true;
        if (!scan.start_any || slot.entry.start > scan.max_start) {
            scan.max_start = slot.entry.start;
        }
        scan.start_any = true;
        if (slot.entry.kind == FAULT_LOG_KIND_BASELINE) {
            scan.baseline_any = true;
            scan.baseline = slot.entry;
        }
    }
    if (scan.occupied == 0u) {
        scan.kind = SECTOR_BLANK;
    } else if (scan.occupied == FAULT_LOG_SLOTS) {
        scan.kind = SECTOR_FULL;
    } else {
        scan.kind = prefix ? SECTOR_PREFIX : SECTOR_DEBRIS;
    }
    return scan;
}

static int rank(sector_kind_t kind)
{
    return kind == SECTOR_PREFIX ? 2 : (kind == SECTOR_FULL ? 1 : 0);
}

/*
 * Settle where a log stands from what both its sectors hold, and give back the
 * highest start number in the entries that may be read. The sector that is
 * appended to is the one holding a run of entries not yet full; with both full
 * it is the one with the higher sequence number. A sector that is not entries
 * run from its start, or the older of two when the current one is full, is read
 * as erase debris and is to be erased before any write; its slots are not
 * entries, the newest entry or a baseline.
 */
static void recover(uint32_t which, bool *start_any, uint32_t *max_start)
{
    log_t *lg = &logs[which];
    const sector_scan_t scan[FAULT_LOG_SECTORS] = { scan_sector(which, 0u),
                                                    scan_sector(which, 1u) };
    uint32_t current = 0u;
    bool readable[FAULT_LOG_SECTORS] = { false, false };
    bool older_usable = false;

    lg->head = 0u;
    lg->older_blank = true;
    lg->older_stale = false;
    lg->erasing = false;
    lg->held_count = 0u;
    lg->dropped = false;
    lg->newest_present = false;
    lg->newest_verifies = false;
    lg->baseline_present = false;
    lg->baseline_in_current = false;

    if (scan[0].kind == SECTOR_BLANK && scan[1].kind == SECTOR_BLANK) {
        current = 0u;
    } else if (scan[0].kind == SECTOR_BLANK || scan[1].kind == SECTOR_BLANK) {
        const uint32_t other = scan[0].kind == SECTOR_BLANK ? 1u : 0u;

        if (scan[other].kind == SECTOR_DEBRIS) {
            current = 1u - other;
            lg->older_blank = false;
            lg->older_stale = true;
        } else {
            current = other;
            lg->head = scan[other].kind == SECTOR_FULL ? FAULT_LOG_SLOTS : scan[other].occupied;
            readable[other] = true;
        }
    } else {
        /* Two sectors that hold verifying entries are told apart by which holds the
         * newest, whatever their shapes: a full sector whose partner is a run of
         * entries left by a cut-off erase is still the one appended after. */
        const bool by_sequence = scan[0].verified_any && scan[1].verified_any &&
                                 scan[0].kind != SECTOR_DEBRIS && scan[1].kind != SECTOR_DEBRIS;

        current = by_sequence ? (scan[1].max_sequence > scan[0].max_sequence ? 1u : 0u)
                  : rank(scan[1].kind) > rank(scan[0].kind) ||
                          (rank(scan[1].kind) == rank(scan[0].kind) &&
                           scan[1].max_sequence > scan[0].max_sequence)
                      ? 1u
                      : 0u;
        const uint32_t other_sector = 1u - current;
        const bool current_partial = scan[current].kind == SECTOR_PREFIX;

        lg->older_blank = false;
        lg->head = current_partial ? scan[current].occupied : FAULT_LOG_SLOTS;
        readable[current] = scan[current].kind != SECTOR_DEBRIS;
        if (current_partial && scan[other_sector].kind == SECTOR_FULL) {
            readable[other_sector] = true;
            older_usable = true;
        } else {
            lg->older_stale = current_partial;
        }
    }
    lg->current = current;

    uint32_t highest = 0u;
    for (uint32_t sector = 0u; sector < FAULT_LOG_SECTORS; sector++) {
        if (!readable[sector]) {
            continue;
        }
        if (scan[sector].verified_any && scan[sector].max_sequence > highest) {
            highest = scan[sector].max_sequence;
        }
        if (scan[sector].start_any) {
            *max_start = *start_any && *max_start > scan[sector].max_start ? *max_start
                                                                         : scan[sector].max_start;
            *start_any = true;
        }
    }
    lg->next_sequence = highest + 1u;

    /* The newest entry is the last one of the sector appended to, or of the full
     * one before it when that has none yet; the baseline the newest that holds
     * one in either. */
    const uint32_t older = 1u - current;
    const sector_scan_t *newest_in = NULL;

    if (readable[current] && scan[current].last_any) {
        newest_in = &scan[current];
    } else if (older_usable) {
        newest_in = &scan[older];
    }
    if (newest_in != NULL && newest_in->last_any) {
        lg->newest_present = true;
        lg->newest_verifies = newest_in->last.state == SLOT_VERIFIED;
        lg->newest = newest_in->last.entry;
    }
    if (readable[current] && scan[current].baseline_any) {
        lg->baseline_present = true;
        lg->baseline_in_current = true;
        lg->baseline = scan[current].baseline;
    } else if (older_usable && scan[older].baseline_any) {
        lg->baseline_present = true;
        lg->baseline = scan[older].baseline;
    }
}

static void tick_clock(void)
{
    const uint32_t now = hw_monotonic_millis();

    elapsed_millis += (uint32_t)(now - last_millis);
    last_millis = now;
}

static uint32_t seconds_since_start(void)
{
    tick_clock();
    return (uint32_t)(elapsed_millis / 1000u);
}

static void hold(uint32_t which, const entry_t *entry)
{
    log_t *lg = &logs[which];

    /* A newer accepted baseline supersedes one still held, so only the newest is
     * kept: a run of passing switch-ons during an erase never drops the baseline
     * that stands. A drop mark the superseded one bore passes to the newer. */
    if (entry->kind == FAULT_LOG_KIND_BASELINE) {
        for (uint32_t i = 0u; i < lg->held_count; i++) {
            if (lg->held[i].kind == FAULT_LOG_KIND_BASELINE) {
                const uint8_t mark = (uint8_t)(lg->held[i].flags & FAULT_LOG_FLAG_ENTRIES_DROPPED);

                for (uint32_t j = i + 1u; j < lg->held_count; j++) {
                    lg->held[j - 1u] = lg->held[j];
                }
                lg->held_count--;
                lg->held[lg->held_count] = *entry;
                lg->held[lg->held_count].flags |= mark;
                if (lg->dropped) {
                    lg->held[lg->held_count].flags |= FAULT_LOG_FLAG_ENTRIES_DROPPED;
                    lg->dropped = false;
                }
                lg->held_count++;
                return;
            }
        }
    }

    if (lg->held_count < FAULT_LOG_HELD_MAX) {
        lg->held[lg->held_count] = *entry;
        /* The first entry that falls due after one was dropped says so. */
        if (lg->dropped) {
            lg->held[lg->held_count].flags |= FAULT_LOG_FLAG_ENTRIES_DROPPED;
            lg->dropped = false;
        }
        lg->held_count++;
    } else {
        lg->dropped = true;
    }
}

/* A baseline that the sector appended to does not hold is carried into it as its
 * first entry, so that the sector holding the only copy can be erased: the same
 * start number and milliamps, marked as carried. */
static bool carry_due(uint32_t which)
{
    return which == START && logs[START].baseline_present && !logs[START].baseline_in_current;
}

/* Program the entry at the front: the carry when one is owed, else the first held.
 * False when the program failed and left its slot blank, which is then tried again
 * at a later pass; a slot that is anything else is used up, as a cut-off write is
 * never programmed again. */
static bool write_front(uint32_t which)
{
    log_t *lg = &logs[which];
    const bool carrying = carry_due(which);
    entry_t entry = carrying ? lg->baseline : lg->held[0];
    uint8_t word[NV_STORE_WORD_BYTES];
    const uint32_t at = lg->current * NV_STORE_SECTOR_BYTES + lg->head * NV_STORE_WORD_BYTES;

    if (carrying) {
        /* A carried copy says only that it is carried: a drop mark belonged to the
         * original's place in the log, not to the new sector's first slot. */
        entry.flags = (uint8_t)((entry.flags & ~FAULT_LOG_FLAG_ENTRIES_DROPPED) | FAULT_LOG_FLAG_CARRIED);
    }

    encode(&entry, lg->next_sequence, word);
    const bool written = nv_store_program(lg->region, at, word, sizeof word);
    if (!written) {
        uint8_t back[NV_STORE_WORD_BYTES];

        if (nv_store_read(lg->region, at, back, sizeof back) && all_erased(back)) {
            return false;
        }
    }
    if (!carrying) {
        for (uint32_t i = 1u; i < lg->held_count; i++) {
            lg->held[i - 1u] = lg->held[i];
        }
        lg->held_count--;
    }
    lg->head++;
    lg->next_sequence++;
    if (!written && (entry.flags & FAULT_LOG_FLAG_ENTRIES_DROPPED) != 0u) {
        /* The mark did not reach the flash: the next entry carries it. */
        lg->dropped = true;
    }
    if (which == FAULT) {
        lg->newest_present = true;
        lg->newest_verifies = written;
        lg->newest = entry;
    } else if (written && entry.kind == FAULT_LOG_KIND_BASELINE) {
        lg->baseline_present = true;
        lg->baseline_in_current = true;
        if (!carrying) {
            lg->baseline = entry;
        }
    }
    return true;
}

static void move_to_other_sector(log_t *lg)
{
    lg->current = 1u - lg->current;
    lg->head = 0u;
    lg->older_blank = false;
    lg->baseline_in_current = false;
}

/* Whether the first and the last slot of the sector just erased read as erased: an
 * erase reported done is not taken as blank until they do. */
static bool erase_reads_back_blank(const log_t *lg)
{
    const uint32_t sector = 1u - lg->current;
    const uint32_t slots[2] = { 0u, FAULT_LOG_SLOTS - 1u };

    for (uint32_t i = 0u; i < 2u; i++) {
        uint8_t word[NV_STORE_WORD_BYTES];

        if (!nv_store_read(lg->region,
                           sector * NV_STORE_SECTOR_BYTES + slots[i] * NV_STORE_WORD_BYTES, word,
                           sizeof word) ||
            !all_erased(word)) {
            return false;
        }
    }
    return true;
}

static void finish_erase(log_t *lg, bool erased)
{
    lg->erasing = false;
    if (!erased) {
        return;
    }
    if (lg->head == FAULT_LOG_SLOTS) {
        move_to_other_sector(lg);
    } else {
        lg->older_blank = true;
        lg->older_stale = false;
    }
}

/* Take the log a step: finish an erase that has ended, move to the other sector
 * when this one is full and that is blank, start an erase when it is not and load
 * power is released, and write what is held when writing is allowed. */
static bool any_erasing(void)
{
    return logs[FAULT].erasing || logs[START].erasing;
}

static void pump(uint32_t which, bool load_power_commanded, bool may_write)
{
    log_t *lg = &logs[which];

    /* One erase at a time, and nothing else on the store while it runs. */
    if (!lg->erasing && any_erasing()) {
        return;
    }

    if (lg->erasing) {
        const nv_store_erase_state_t state = nv_store_erase_poll();

        if (state == NV_STORE_ERASE_RUNNING) {
            return;
        }
        finish_erase(lg, state == NV_STORE_ERASE_DONE && erase_reads_back_blank(lg));
    }
    if (lg->head == FAULT_LOG_SLOTS && lg->older_blank) {
        move_to_other_sector(lg);
    }
    if (lg->older_stale && !lg->erasing) {
        if (!load_power_commanded && nv_store_erase_start(lg->region, 1u - lg->current)) {
            lg->erasing = true;
        }
        return;
    }
    if (may_write) {
        bool carry_attempted = false;

        while ((lg->held_count > 0u || carry_due(which)) && lg->head < FAULT_LOG_SLOTS &&
               !lg->erasing) {
            /* A carry is tried once a pass: one that fails goes on failing, and
             * trying again would use up the sector within one call. */
            if (carry_due(which)) {
                if (carry_attempted) {
                    break;
                }
                carry_attempted = true;
            }
            if (!write_front(which)) {
                break;
            }
        }
    }
    /* The older sector is not erased while a carry is owed: it may hold the only
     * copy of the baseline. */
    if (lg->head == FAULT_LOG_SLOTS && !lg->older_blank && !lg->erasing &&
        !carry_due(which) && !load_power_commanded &&
        nv_store_erase_start(lg->region, 1u - lg->current)) {
        lg->erasing = true;
    }
}

void fault_log_start(void)
{
    bool start_any = false;
    uint32_t highest = 0u;

    logs[FAULT].region = NV_STORE_FAULT_LOG;
    logs[START].region = NV_STORE_START_LOG;
    recover(FAULT, &start_any, &highest);
    recover(START, &start_any, &highest);
    start_number = start_any ? highest + 1u : 1u;
    elapsed_millis = 0u;
    last_millis = hw_monotonic_millis();

    const entry_t first = { FAULT_LOG_KIND_START, 0u, 0u, start_number, 0u, HW_FAULT_NO_READING,
                            HW_FAULT_NO_READING };
    hold(START, &first);
}

void hw_fault_record(const hw_fault_observation_t *observation)
{
    entry_t entry;

    if (observation == NULL ||
        (observation->kind != HW_FAULT_KIND_FAULT &&
         observation->kind != HW_FAULT_KIND_ACKNOWLEDGEMENT) ||
        observation->condition < HW_FAULT_NOT_CONFIRMED ||
        observation->condition > HW_FAULT_SWITCH_ON_WELD ||
        (unsigned)observation->calibration > (unsigned)HW_CALIBRATION_CALIBRATED) {
        return;
    }
    entry.kind = observation->kind == HW_FAULT_KIND_FAULT ? (uint8_t)FAULT_LOG_KIND_FAULT
                                                          : (uint8_t)FAULT_LOG_KIND_ACKNOWLEDGEMENT;
    entry.condition = (uint8_t)observation->condition;
    entry.flags = (uint8_t)((observation->in_service ? FAULT_LOG_FLAG_IN_SERVICE : 0u) |
                            (observation->load_power_commanded ? FAULT_LOG_FLAG_LOAD_POWER : 0u) |
                            ((uint32_t)observation->calibration << FAULT_LOG_FLAG_CALIBRATION_SHIFT));
    entry.start = start_number;
    entry.seconds = seconds_since_start();
    entry.measured = observation->measured_milli;
    entry.baseline = observation->baseline_milli;
    hold(FAULT, &entry);
}

void hw_fault_baseline_accept(int32_t baseline_milli, hw_calibration_state_t calibration)
{
    entry_t entry;

    if ((unsigned)calibration > (unsigned)HW_CALIBRATION_CALIBRATED) {
        return;
    }
    entry.kind = FAULT_LOG_KIND_BASELINE;
    entry.condition = 0u;
    entry.flags = (uint8_t)(FAULT_LOG_FLAG_LOAD_POWER |
                            ((uint32_t)calibration << FAULT_LOG_FLAG_CALIBRATION_SHIFT));
    entry.start = start_number;
    entry.seconds = seconds_since_start();
    entry.measured = HW_FAULT_NO_READING;
    entry.baseline = baseline_milli;
    hold(START, &entry);
}

void hw_fault_service(bool load_power_commanded)
{
    tick_clock();
    pump(FAULT, load_power_commanded, !load_power_commanded);
    pump(START, load_power_commanded, hw_outputs_commanded_off());
}

hw_fault_newest_t hw_fault_newest(void)
{
    const log_t *lg = &logs[FAULT];
    hw_fault_newest_t newest = { false, false, HW_FAULT_KIND_FAULT, HW_FAULT_NOT_CONFIRMED, false };

    newest.present = lg->newest_present;
    if (!lg->newest_present || !lg->newest_verifies) {
        return newest;
    }
    newest.verifies = true;
    newest.kind = lg->newest.kind == FAULT_LOG_KIND_FAULT ? HW_FAULT_KIND_FAULT
                                                            : HW_FAULT_KIND_ACKNOWLEDGEMENT;
    newest.condition = (hw_fault_condition_t)lg->newest.condition;
    newest.in_service = (lg->newest.flags & FAULT_LOG_FLAG_IN_SERVICE) != 0u;
    return newest;
}

bool hw_fault_last_baseline(int32_t *baseline_milli)
{
    if (!logs[START].baseline_present) {
        return false;
    }
    if (baseline_milli != NULL) {
        *baseline_milli = logs[START].baseline.baseline;
    }
    return true;
}

uint32_t hw_fault_start_number(void)
{
    return start_number;
}
