/*
 * How each condition is shown, read from the one declared indication table.
 *
 * DEC-CONDITION-INDICATION-DECLARED-IN-ONE-TABLE puts the keys a condition
 * lights, their rhythm, its sound and what the dials do in one declaration,
 * params/indication.declaration, rather than in the code that raises the
 * condition. Changing how a condition is shown then touches no code at all, and
 * the whole set can be checked at once for two conditions that look alike.
 *
 * This header carries the vocabulary the table is written in, the record it is
 * read into, the reasons a table is refused, and the lookup that answers what
 * the panel shows for a set of active conditions. It carries no showing of its
 * own: no key, rhythm, sound or dial behaviour for any condition is written
 * here or in the loader behind it.
 *
 * The keys, classes, sounds, dial behaviours and repeats are closed
 * vocabularies, declared here once with the words the table spells them in.
 * Rhythms are not: the table names and defines its own, because a rhythm is a
 * pair of timings and the table is where timings live.
 */
#ifndef INDICATION_DECLARATION_H
#define INDICATION_DECLARATION_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "indication_condition.h"
#include "plant_origin.h"

/* The panel's keys, each carrying the indicator a showing lights. */
typedef enum {
    INDICATION_KEY_PWR = 0,
    INDICATION_KEY_MAN,
    INDICATION_KEY_ONE,
    INDICATION_KEY_TWO,
    INDICATION_KEY_PRG,
    INDICATION_KEY_COUNT
} indication_key_t;

#define INDICATION_KEY_WORDS                                                                       \
    {                                                                                              \
        "PWR", "MAN", "ONE", "TWO", "PRG"                                                          \
    }

/* What kind of condition an entry shows. Only disconnect may light every key. */
typedef enum {
    INDICATION_CLASS_WAIT = 0,
    INDICATION_CLASS_READY,
    INDICATION_CLASS_NEEDS_YOU,
    INDICATION_CLASS_DISCONNECT,
    INDICATION_CLASS_COUNT
} indication_class_t;

#define INDICATION_CLASS_WORDS                                                                     \
    {                                                                                              \
        "wait", "ready", "needs-you", "disconnect"                                                 \
    }

/* The buzzer's sounds. Each is defined once in the table, and no two alike. */
typedef enum {
    INDICATION_SOUND_READY = 0,
    INDICATION_SOUND_FINISHED,
    INDICATION_SOUND_NEEDS_YOU,
    INDICATION_SOUND_FAULT,
    INDICATION_SOUND_DISCONNECT,
    INDICATION_SOUND_COUNT
} indication_sound_id_t;

#define INDICATION_SOUND_WORDS                                                                     \
    {                                                                                              \
        "ready", "finished", "needs-you", "fault", "disconnect"                                    \
    }

/* What an entry names for its sound when it sounds nothing. */
#define INDICATION_SOUND_NONE_WORD "none"

/* Whether a sound plays its beeps once or over and over. */
typedef enum {
    INDICATION_REPEAT_ONCE = 0,
    INDICATION_REPEAT_REPEATING,
    INDICATION_REPEAT_COUNT
} indication_repeat_t;

#define INDICATION_REPEAT_WORDS                                                                    \
    {                                                                                              \
        "once", "repeating"                                                                        \
    }

/* What the dials do while an entry owns the panel. */
typedef enum { INDICATION_DIALS_REST = 0, INDICATION_DIALS_COUNT } indication_dials_t;

#define INDICATION_DIALS_WORDS                                                                     \
    {                                                                                              \
        "rest"                                                                                     \
    }

/* The longest name a table or a refusal may carry, terminator included. */
#define INDICATION_NAME_MAX 64

/*
 * The longest full field name a refusal names, terminator included: the longest
 * rhythm name the table admits between "rhythm." and ".off".
 */
#define INDICATION_FIELD_NAME_MAX (INDICATION_NAME_MAX + sizeof("rhythm..off") - 1u)

/* The most rhythms one table may name. */
#define INDICATION_RHYTHM_MAX 8

/* A rhythm: how long a lit key is on, then off. Off of nothing is steady. */
typedef struct {
    char name[INDICATION_NAME_MAX];
    uint32_t on_ms;
    uint32_t off_ms;
} indication_rhythm_t;

/*
 * A sound: a run of beeps, each on for on_ms with off_ms between them, played
 * once or repeated. A repeating sound starts again off_ms after its last beep.
 */
typedef struct {
    uint32_t beeps;
    uint32_t on_ms;
    uint32_t off_ms;
    indication_repeat_t repeat;
} indication_sound_t;

/* One condition's entry: how it is shown while it owns the panel. */
typedef struct {
    uint32_t rank;
    indication_class_t class_of;
    /* One bit per key, at the bit of its indication_key_t. */
    uint32_t keys;
    /* Index into the table's rhythms. */
    size_t rhythm;
    bool sounds;
    indication_sound_id_t sound;
    indication_dials_t dials;
} indication_entry_t;

/* The whole table, as read. */
typedef struct {
    size_t rhythm_count;
    indication_rhythm_t rhythms[INDICATION_RHYTHM_MAX];
    indication_sound_t sounds[INDICATION_SOUND_COUNT];
    indication_entry_t entries[INDICATION_CONDITION_COUNT];
} indication_table_t;

/* Why a table was refused. */
typedef enum {
    /* Nothing was wrong; the table is populated. */
    INDICATION_DECLARATION_OK = 0,
    /* The table holds no line other than comments and blanks. */
    INDICATION_DECLARATION_EMPTY,
    /* A line is not a comment, not blank, and not `name = value`. */
    INDICATION_DECLARATION_MALFORMED,
    /* A line names a field nothing in this table reads. */
    INDICATION_DECLARATION_UNKNOWN_FIELD,
    /* A field this table reads is declared nowhere. */
    INDICATION_DECLARATION_MISSING_FIELD,
    /* A rhythm or sound field is given more than once. */
    INDICATION_DECLARATION_DEFINED_TWICE,
    /* An entry names a rhythm the table does not define. */
    INDICATION_DECLARATION_UNDEFINED_RHYTHM,
    /* An entry names a sound that is not one of the sounds, or none. */
    INDICATION_DECLARATION_UNDEFINED_SOUND,
    /* An entry lights a key that is not a key, names one twice, or none. */
    INDICATION_DECLARATION_UNKNOWN_KEY,
    /* An entry's class is not one of the classes. */
    INDICATION_DECLARATION_UNKNOWN_CLASS,
    /* A dial behaviour or a repeat is not one of its words. */
    INDICATION_DECLARATION_UNKNOWN_VALUE,
    /* A figure is not in its unit. */
    INDICATION_DECLARATION_UNIT_MISMATCH,
    /* A figure or rank is outside what this table admits. */
    INDICATION_DECLARATION_OUT_OF_RANGE,
    /* A figure or rank is missing or is not a whole number. */
    INDICATION_DECLARATION_NOT_WHOLE,
    /* A rhythm's name, or the rhythm or sound an entry names, is longer than
       INDICATION_NAME_MAX admits. */
    INDICATION_DECLARATION_NAME_TOO_LONG,
    /* A figure carries no origin, or an origin with no account. */
    INDICATION_DECLARATION_ORIGIN,
    /* The table names more rhythms than it may. */
    INDICATION_DECLARATION_TOO_MANY_RHYTHMS,
    /* An entry names a condition the firmware cannot raise. */
    INDICATION_DECLARATION_UNKNOWN_CONDITION,
    /* A condition the firmware can raise has no entry. */
    INDICATION_DECLARATION_CONDITION_WITHOUT_ENTRY,
    /* A condition has more than one entry. */
    INDICATION_DECLARATION_CONDITION_WITH_TWO_ENTRIES,
    /* Two entries share a rank. Names the pair. */
    INDICATION_DECLARATION_RANK_SHARED,
    /*
     * Two sounds are heard alike: the same tones, of the same length, the same
     * gap apart, once or repeating alike, whatever beeps, on and off they were
     * declared with. Beeps with no gap run together into one tone; the gap
     * after a sound played once is not heard; a repeating sound with one gap
     * throughout is one beep repeated whatever its count. Names the pair.
     */
    INDICATION_DECLARATION_SOUNDS_ALIKE,
    /* Two entries light the same keys with the same timings. Names the pair. */
    INDICATION_DECLARATION_ENTRIES_ALIKE,
    /* An entry outside the disconnect class lights every key. */
    INDICATION_DECLARATION_ALL_KEYS_OUTSIDE_DISCONNECT
} indication_declaration_fault_t;

/*
 * What was wrong with a refused table. `line` is the one-based line the fault
 * was found on, and zero for one found over the whole table. `name` is what
 * the fault is about -- the field, condition, entry or sound -- and `other` is
 * the second of a pair, or the word that was not understood.
 */
typedef struct {
    indication_declaration_fault_t fault;
    uint32_t line;
    char name[INDICATION_FIELD_NAME_MAX];
    char other[INDICATION_NAME_MAX];
} indication_declaration_error_t;

/*
 * Read an indication table into `table`, and refuse it unless it is whole,
 * one to one with indication_condition_t, and distinct.
 *
 * Each line is `name = value`. A rhythm is `rhythm.<name>.on` and
 * `rhythm.<name>.off`; a sound is `sound.<sound>.beeps`, `.on`, `.off` and
 * `.repeat`; an entry is `entry.<condition>.rank`, `.class`, `.keys`,
 * `.rhythm`, `.sound` and `.dials`. Every timing and beep count is a figure
 * with its unit and the origin annotation every declared figure in this
 * project carries; the other fields are words.
 *
 * Returns false, writing the fault into `error`, when the text or the table is
 * null or the table is refused. Returns false and writes nothing when `error`
 * is null. `table` is written only when the whole table is admitted.
 */
bool indication_declaration_load(const char *text, size_t length, indication_table_t *table,
                                 indication_declaration_error_t *error);

/*
 * Say what was wrong with a refused table, in words naming the field,
 * condition, entry or pair. Always terminates `buffer` when `size` is not zero.
 */
void indication_declaration_describe(const indication_declaration_error_t *error, char *buffer,
                                     size_t size);

/* What the panel shows. */
typedef struct {
    /* Whether any condition owns the panel. False for no active condition. */
    bool shown;
    indication_condition_t condition;
    uint32_t keys;
    uint32_t on_ms;
    uint32_t off_ms;
    bool sounds;
    indication_sound_id_t sound_id;
    indication_sound_t sound;
    indication_dials_t dials;
} indication_showing_t;

/*
 * What the panel shows for the conditions marked in `active`: the keys,
 * rhythm, sound and dial behaviour of the highest-ranked active condition's
 * entry alone, and nothing lit or sounding with the dials at rest when none is
 * active. Returns false and writes nothing when any argument is null.
 */
bool indication_show(const indication_table_t *table, const bool active[INDICATION_CONDITION_COUNT],
                     indication_showing_t *showing);

#endif /* INDICATION_DECLARATION_H */
