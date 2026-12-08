/*
 * The indication table, params/indication.declaration, read through the one
 * loader the target runs.
 *
 * Every test starts from the declaration the target carries, opened from the
 * path the build pins the host tier to. The first test fails, printing the
 * refusal, when the shipped table is refused; the build that embeds the table
 * stops on it first, through the same loader. The seeded faults are each one edit to the shipped text, so a
 * test fails if the loader stops refusing that edit, and keeps meaning
 * something when the table is legitimately changed elsewhere.
 */
#include <unity.h>

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "indication_condition.h"
#include "indication_declaration.h"

#define TEXT_MAX 32768u

static char shipped[TEXT_MAX];
static size_t shipped_length;

static char variant[TEXT_MAX];
static size_t variant_length;

static indication_table_t table;
static indication_declaration_error_t fault;
static char reason[256];

static const char *const CONDITION_WORD[] = INDICATION_CONDITION_WORDS;
static const char *const SOUND_WORD[] = INDICATION_SOUND_WORDS;
static const char *const CLASS_WORD[] = INDICATION_CLASS_WORDS;

#define KEY(k) (1u << (unsigned)(INDICATION_KEY_##k))
#define ALL_KEYS (KEY(PWR) | KEY(MAN) | KEY(ONE) | KEY(TWO) | KEY(PRG))

void setUp(void)
{
    FILE *const handle = fopen(REFERENCE_INDICATION_PATH, "rb");
    TEST_ASSERT_NOT_NULL_MESSAGE(handle, "could not open the indication table the build pins");
    shipped_length = fread(shipped, 1u, sizeof(shipped) - 1u, handle);
    (void)fclose(handle);
    TEST_ASSERT_TRUE(shipped_length > 0u);
    TEST_ASSERT_TRUE(shipped_length < sizeof(shipped) - 1u);
    shipped[shipped_length] = '\0';

    memcpy(variant, shipped, shipped_length + 1u);
    variant_length = shipped_length;
    memset(&table, 0, sizeof(table));
    memset(&fault, 0, sizeof(fault));
    reason[0] = '\0';
}

void tearDown(void)
{
}

/* Replace the one occurrence of `find` in the variant with `with`. */
static void edit(const char *find, const char *with)
{
    char *const at = strstr(variant, find);
    TEST_ASSERT_NOT_NULL_MESSAGE(at, find);
    TEST_ASSERT_NULL_MESSAGE(strstr(at + 1, find), "the seeded edit is not unique");
    const size_t find_length = strlen(find);
    const size_t with_length = strlen(with);
    const size_t tail = variant_length - (size_t)(at - variant) - find_length;
    TEST_ASSERT_TRUE(variant_length - find_length + with_length < sizeof(variant));
    memmove(at + with_length, at + find_length, tail + 1u);
    memcpy(at, with, with_length);
    variant_length = variant_length - find_length + with_length;
}

static void append(const char *text)
{
    const size_t length = strlen(text);
    TEST_ASSERT_TRUE(variant_length + length < sizeof(variant));
    memcpy(variant + variant_length, text, length + 1u);
    variant_length += length;
}

/* Remove every line of the variant that starts with `prefix`. */
static void remove_lines(const char *prefix)
{
    const size_t prefix_length = strlen(prefix);
    size_t read = 0u;
    size_t written = 0u;
    bool removed = false;
    while (read < variant_length) {
        size_t end = read;
        while (end < variant_length && variant[end] != '\n') {
            end++;
        }
        if (end < variant_length) {
            end++;
        }
        const bool drop = (end - read) >= prefix_length &&
                          memcmp(variant + read, prefix, prefix_length) == 0;
        if (drop) {
            removed = true;
        } else {
            memmove(variant + written, variant + read, end - read);
            written += end - read;
        }
        read = end;
    }
    variant[written] = '\0';
    variant_length = written;
    TEST_ASSERT_TRUE_MESSAGE(removed, prefix);
}

static bool load_variant(void)
{
    const bool loaded = indication_declaration_load(variant, variant_length, &table, &fault);
    indication_declaration_describe(&fault, reason, sizeof(reason));
    return loaded;
}

/*
 * The variant is refused for `expected`, and the refusal printed names `name`
 * and, when given, `other`.
 */
static void expect_refused(indication_declaration_fault_t expected, const char *name,
                           const char *other)
{
    TEST_ASSERT_FALSE_MESSAGE(load_variant(), "a seeded fault was admitted");
    TEST_ASSERT_EQUAL_INT_MESSAGE((int)expected, (int)fault.fault, reason);
    if (name != NULL) {
        TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, name), reason);
    }
    if (other != NULL) {
        TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, other), reason);
    }
}

static void load_shipped(void)
{
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
}

static const indication_entry_t *entry_of(indication_condition_t condition)
{
    return &table.entries[condition];
}

static const indication_rhythm_t *rhythm_of(indication_condition_t condition)
{
    return &table.rhythms[entry_of(condition)->rhythm];
}

/* ---- C1: one embedded declaration, the six entries, refusals --------------- */

/*
 * The decision's six defaults, in rank order. Written here from
 * DEC-CONDITION-INDICATION-DECLARED-IN-ONE-TABLE, not read from the table, so
 * a table edit that drifts from the decision is noticed.
 */
typedef struct {
    indication_condition_t condition;
    uint32_t rank;
    indication_class_t class_of;
    uint32_t keys;
    const char *rhythm;
    uint32_t on_ms;
    uint32_t off_ms;
    const char *sound;
} decided_t;

static const decided_t DECIDED[INDICATION_CONDITION_COUNT] = {
    {INDICATION_CONDITION_CHECKING_OR_RETRYING, 1u, INDICATION_CLASS_WAIT, KEY(PWR), "slow", 500u,
     500u, "none"},
    {INDICATION_CONDITION_READY, 2u, INDICATION_CLASS_READY, KEY(PWR), "steady", 0u, 0u, "ready"},
    {INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED, 3u, INDICATION_CLASS_NEEDS_YOU, KEY(PWR),
     "fast", 125u, 125u, "needs-you"},
    {INDICATION_CONDITION_CHECKS_CANNOT_RUN, 4u, INDICATION_CLASS_NEEDS_YOU, KEY(PWR) | KEY(MAN),
     "fast", 125u, 125u, "needs-you"},
    {INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF, 5u, INDICATION_CLASS_NEEDS_YOU,
     KEY(PWR) | KEY(PRG), "fast", 125u, 125u, "fault"},
    {INDICATION_CONDITION_CONTACT_WELDED, 6u, INDICATION_CLASS_DISCONNECT, ALL_KEYS, "fast", 125u,
     125u, "disconnect"},
};

/*
 * The first condition whose entry in the loaded table names a different sound
 * from the decision's, or INDICATION_CONDITION_COUNT when every entry's sound
 * is the decision's. Sound names are compared, as the leaf settles.
 */
static size_t first_sound_differing_from_the_decision(void)
{
    for (size_t at = 0u; at < (size_t)INDICATION_CONDITION_COUNT; at++) {
        const decided_t *decided = &DECIDED[at];
        const indication_entry_t *entry = entry_of(decided->condition);
        const char *sound = entry->sounds ? SOUND_WORD[entry->sound] : INDICATION_SOUND_NONE_WORD;
        if (strcmp(decided->sound, sound) != 0) {
            return (size_t)decided->condition;
        }
    }
    return (size_t)INDICATION_CONDITION_COUNT;
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_the_shipped_table_is_admitted_or_the_build_fails_printing_why(void)
{
    load_shipped();
    TEST_ASSERT_EQUAL_INT((int)INDICATION_DECLARATION_OK, (int)fault.fault);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_the_six_entries_are_the_decisions_field_by_field(void)
{
    load_shipped();
    for (size_t at = 0u; at < (size_t)INDICATION_CONDITION_COUNT; at++) {
        const decided_t *decided = &DECIDED[at];
        const char *const which = CONDITION_WORD[decided->condition];
        const indication_entry_t *entry = entry_of(decided->condition);
        const indication_rhythm_t *rhythm = rhythm_of(decided->condition);

        TEST_ASSERT_EQUAL_UINT32_MESSAGE(decided->rank, entry->rank, which);
        TEST_ASSERT_EQUAL_STRING_MESSAGE(CLASS_WORD[decided->class_of],
                                         CLASS_WORD[entry->class_of], which);
        TEST_ASSERT_EQUAL_HEX32_MESSAGE(decided->keys, entry->keys, which);
        TEST_ASSERT_EQUAL_STRING_MESSAGE(decided->rhythm, rhythm->name, which);
        TEST_ASSERT_EQUAL_UINT32_MESSAGE(decided->off_ms, rhythm->off_ms, which);
        if (decided->off_ms != 0u) {
            TEST_ASSERT_EQUAL_UINT32_MESSAGE(decided->on_ms, rhythm->on_ms, which);
        }
        TEST_ASSERT_EQUAL_INT_MESSAGE((int)INDICATION_DIALS_REST, (int)entry->dials, which);
    }
    const size_t differing = first_sound_differing_from_the_decision();
    TEST_ASSERT_EQUAL_MESSAGE((size_t)INDICATION_CONDITION_COUNT, differing,
                              differing < (size_t)INDICATION_CONDITION_COUNT
                                  ? CONDITION_WORD[differing]
                                  : "every sound is the decision's");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_an_entry_whose_sound_differs_from_the_decision_is_noticed(void)
{
    edit("entry.load-draws-while-off.sound = fault\n",
         "entry.load-draws-while-off.sound = needs-you\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
    TEST_ASSERT_EQUAL((size_t)INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF,
                      first_sound_differing_from_the_decision());

    /* A sound taken away from an entry is noticed as well. */
    setUp();
    edit("entry.ready.sound = ready\n", "entry.ready.sound = none\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
    TEST_ASSERT_EQUAL((size_t)INDICATION_CONDITION_READY,
                      first_sound_differing_from_the_decision());

    /* And the shipped table is not. */
    setUp();
    load_shipped();
    TEST_ASSERT_EQUAL((size_t)INDICATION_CONDITION_COUNT,
                      first_sound_differing_from_the_decision());
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_the_five_sounds_are_declared_with_their_beep_timings_and_differ(void)
{
    load_shipped();
    for (size_t sound = 0u; sound < (size_t)INDICATION_SOUND_COUNT; sound++) {
        TEST_ASSERT_TRUE_MESSAGE(table.sounds[sound].beeps >= 1u, SOUND_WORD[sound]);
        TEST_ASSERT_TRUE_MESSAGE(table.sounds[sound].on_ms >= 1u, SOUND_WORD[sound]);
    }
    TEST_ASSERT_EQUAL_INT((int)INDICATION_REPEAT_REPEATING,
                          (int)table.sounds[INDICATION_SOUND_DISCONNECT].repeat);
    TEST_ASSERT_EQUAL_STRING("ready", SOUND_WORD[INDICATION_SOUND_READY]);
    TEST_ASSERT_EQUAL_STRING("finished", SOUND_WORD[INDICATION_SOUND_FINISHED]);
    TEST_ASSERT_EQUAL_STRING("needs-you", SOUND_WORD[INDICATION_SOUND_NEEDS_YOU]);
    TEST_ASSERT_EQUAL_STRING("fault", SOUND_WORD[INDICATION_SOUND_FAULT]);
    TEST_ASSERT_EQUAL_STRING("disconnect", SOUND_WORD[INDICATION_SOUND_DISCONNECT]);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_an_empty_table_is_refused(void)
{
    TEST_ASSERT_FALSE(indication_declaration_load("", 0u, &table, &fault));
    TEST_ASSERT_EQUAL_INT((int)INDICATION_DECLARATION_EMPTY, (int)fault.fault);
    indication_declaration_describe(&fault, reason, sizeof(reason));
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "empty"), reason);

    static const char ONLY_COMMENTS[] = "# a header and nothing else\n\n   \n# more\n";
    TEST_ASSERT_FALSE(
        indication_declaration_load(ONLY_COMMENTS, sizeof(ONLY_COMMENTS) - 1u, &table, &fault));
    TEST_ASSERT_EQUAL_INT((int)INDICATION_DECLARATION_EMPTY, (int)fault.fault);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_missing_field_is_refused_naming_it(void)
{
    remove_lines("entry.checks-cannot-run.dials");
    expect_refused(INDICATION_DECLARATION_MISSING_FIELD, "entry.checks-cannot-run.dials", NULL);

    setUp();
    remove_lines("rhythm.slow.off");
    expect_refused(INDICATION_DECLARATION_MISSING_FIELD, "rhythm.slow.off", NULL);

    setUp();
    remove_lines("sound.finished.repeat");
    expect_refused(INDICATION_DECLARATION_MISSING_FIELD, "sound.finished.repeat", NULL);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_missing_field_of_the_longest_rhythm_name_is_still_named(void)
{
    /* 63 characters: the longest rhythm name the table admits. */
#define LONGEST "abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyzabcdefghijk"
    TEST_ASSERT_EQUAL_size_t(INDICATION_NAME_MAX - 1u, strlen(LONGEST));
    append("rhythm." LONGEST ".on = 100 ms @estimated the longest name\n");
    expect_refused(INDICATION_DECLARATION_MISSING_FIELD, "rhythm." LONGEST ".off", NULL);

    setUp();
    append("rhythm." LONGEST ".off = 100 ms @estimated the longest name\n");
    expect_refused(INDICATION_DECLARATION_MISSING_FIELD, "rhythm." LONGEST ".on", NULL);
#undef LONGEST
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_an_unknown_field_is_refused_naming_it(void)
{
    append("entry.ready.colour = green\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_FIELD, "entry.ready.colour", NULL);

    setUp();
    append("rhythm.slow.duty = 50 ms @estimated a field rhythms do not have\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_FIELD, "rhythm.slow.duty", NULL);

    setUp();
    append("sound.chime.beeps = 2 beeps @estimated a sound that is not one of the five\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_FIELD, "sound.chime.beeps", NULL);

    setUp();
    append("buzzer.volume = loud\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_FIELD, "buzzer.volume", NULL);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_an_undefined_rhythm_or_sound_name_is_refused_naming_it(void)
{
    edit("entry.ready.rhythm = steady\n", "entry.ready.rhythm = glowing\n");
    expect_refused(INDICATION_DECLARATION_UNDEFINED_RHYTHM, "ready", "glowing");

    setUp();
    edit("entry.ready.sound = ready\n", "entry.ready.sound = chime\n");
    expect_refused(INDICATION_DECLARATION_UNDEFINED_SOUND, "ready", "chime");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_name_defined_twice_is_refused_naming_it(void)
{
    append("rhythm.fast.on = 100 ms @estimated a second definition of the fast flash\n");
    expect_refused(INDICATION_DECLARATION_DEFINED_TWICE, "rhythm.fast.on", NULL);

    setUp();
    append("sound.fault.beeps = 4 beeps @estimated a second definition of the fault sound\n");
    expect_refused(INDICATION_DECLARATION_DEFINED_TWICE, "sound.fault.beeps", NULL);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_an_unknown_key_or_class_is_refused_naming_it(void)
{
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = PWR, STEAM\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_KEY, "entry.checks-cannot-run.keys", "STEAM");

    setUp();
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = PWR, PWR\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_KEY, "entry.checks-cannot-run.keys", "PWR");

    setUp();
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = PWR,\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_KEY, "entry.checks-cannot-run.keys", NULL);

    setUp();
    edit("entry.ready.class = ready\n", "entry.ready.class = urgent\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_CLASS, "entry.ready.class", "urgent");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_two_entries_of_one_rank_are_refused_naming_both(void)
{
    edit("entry.ready.rank = 2\n", "entry.ready.rank = 5\n");
    expect_refused(INDICATION_DECLARATION_RANK_SHARED, "ready", "load-draws-while-off");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_two_sounds_with_equal_beep_timings_and_repeat_are_refused_naming_both(void)
{
    /* finished made to sound as fault does: two beeps of 750 ms, 250 ms apart, once. */
    edit("sound.finished.on = 250 ms", "sound.finished.on = 750 ms");
    expect_refused(INDICATION_DECLARATION_SOUNDS_ALIKE, "finished", "fault");

    /* The same timings and a different repeat are two sounds, not one. */
    setUp();
    edit("sound.finished.on = 250 ms", "sound.finished.on = 750 ms");
    edit("sound.finished.repeat = once\n", "sound.finished.repeat = repeating\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);

    /* A single beep played once has no gap that is heard, so its gap is not
       what tells it from another. */
    setUp();
    edit("sound.disconnect.repeat = repeating\n", "sound.disconnect.repeat = once\n");
    edit("sound.disconnect.on = 125 ms", "sound.disconnect.on = 500 ms");
    expect_refused(INDICATION_DECLARATION_SOUNDS_ALIKE, "ready", "disconnect");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_two_sounds_heard_alike_are_refused_whatever_their_fields(void)
{
    /* Beeps with no gap run together: two 250 ms beeps with nothing between
       them, played once, are ready's one 500 ms tone. */
    edit("sound.finished.off = 250 ms", "sound.finished.off = 0 ms");
    expect_refused(INDICATION_DECLARATION_SOUNDS_ALIKE, "ready", "finished");
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "heard alike"), reason);

    /* The same with a different total length is a different tone. */
    setUp();
    edit("sound.finished.off = 250 ms", "sound.finished.off = 0 ms");
    edit("sound.finished.on = 250 ms", "sound.finished.on = 300 ms");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);

    /* A repeating sound with one gap throughout is one beep over and over, so
       three 125/125 beeps repeating are disconnect's one 125/125 beep
       repeating. */
    setUp();
    edit("sound.needs-you.repeat = once\n", "sound.needs-you.repeat = repeating\n");
    expect_refused(INDICATION_DECLARATION_SOUNDS_ALIKE, "needs-you", "disconnect");

    /* Repeating with another gap is another sound. */
    setUp();
    edit("sound.needs-you.repeat = once\n", "sound.needs-you.repeat = repeating\n");
    edit("sound.needs-you.off = 125 ms", "sound.needs-you.off = 250 ms");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);

    /* Any two repeating sounds with no gap are one unbroken tone, whatever
       their beeps and on times. */
    setUp();
    edit("sound.disconnect.off = 125 ms", "sound.disconnect.off = 0 ms");
    edit("sound.fault.repeat = once\n", "sound.fault.repeat = repeating\n");
    edit("sound.fault.off = 250 ms", "sound.fault.off = 0 ms");
    expect_refused(INDICATION_DECLARATION_SOUNDS_ALIKE, "fault", "disconnect");

    /* An unbroken repeating tone and a single tone played once are not alike. */
    setUp();
    edit("sound.disconnect.off = 125 ms", "sound.disconnect.off = 0 ms");
    edit("sound.disconnect.on = 125 ms", "sound.disconnect.on = 500 ms");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_too_many_rhythms_are_refused_naming_the_first_over(void)
{
    append("rhythm.r4.on = 100 ms @estimated a fourth rhythm\n"
           "rhythm.r4.off = 100 ms @estimated a fourth rhythm\n"
           "rhythm.r5.on = 110 ms @estimated a fifth rhythm\n"
           "rhythm.r6.on = 120 ms @estimated a sixth rhythm\n"
           "rhythm.r7.on = 130 ms @estimated a seventh rhythm\n"
           "rhythm.r8.on = 140 ms @estimated an eighth rhythm\n"
           "rhythm.r9.on = 150 ms @estimated a ninth rhythm\n");
    expect_refused(INDICATION_DECLARATION_TOO_MANY_RHYTHMS, "r9", NULL);
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "too many rhythms"), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_name_longer_than_the_table_admits_is_refused_naming_its_line(void)
{
    /* 64 characters: one more than a name may hold beside its terminator. */
    append("rhythm.abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyzabcdefghijkl.on = "
           "100 ms @estimated a rhythm with too long a name\n");
    expect_refused(INDICATION_DECLARATION_NAME_TOO_LONG, "rhythm.abcdefghij", NULL);
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "longer than"), reason);

    setUp();
    edit("entry.ready.rhythm = steady\n",
         "entry.ready.rhythm = abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyzabcdefghijkl\n");
    expect_refused(INDICATION_DECLARATION_NAME_TOO_LONG, "entry.ready.rhythm", NULL);

    setUp();
    edit("entry.ready.sound = ready\n",
         "entry.ready.sound = abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyzabcdefghijkl\n");
    expect_refused(INDICATION_DECLARATION_NAME_TOO_LONG, "entry.ready.sound", NULL);

    /* 63 characters is a name the table holds: refused only as undefined. */
    setUp();
    edit("entry.ready.rhythm = steady\n",
         "entry.ready.rhythm = abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyzabcdefghijk\n");
    expect_refused(INDICATION_DECLARATION_UNDEFINED_RHYTHM, "ready",
                   "abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyzabcdefghijk");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_rank_or_beep_count_outside_its_range_is_refused_naming_it(void)
{
    edit("entry.ready.rank = 2\n", "entry.ready.rank = 0\n");
    expect_refused(INDICATION_DECLARATION_OUT_OF_RANGE, "entry.ready.rank", NULL);

    setUp();
    edit("entry.ready.rank = 2\n", "entry.ready.rank = 1001\n");
    expect_refused(INDICATION_DECLARATION_OUT_OF_RANGE, "entry.ready.rank", NULL);

    /* The bounds themselves are admitted. */
    setUp();
    edit("entry.contact-welded.rank = 6\n", "entry.contact-welded.rank = 1000\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);

    setUp();
    edit("sound.ready.beeps = 1 beeps", "sound.ready.beeps = 0 beeps");
    expect_refused(INDICATION_DECLARATION_OUT_OF_RANGE, "sound.ready.beeps", NULL);

    setUp();
    edit("sound.ready.beeps = 1 beeps", "sound.ready.beeps = 17 beeps");
    expect_refused(INDICATION_DECLARATION_OUT_OF_RANGE, "sound.ready.beeps", NULL);

    setUp();
    edit("sound.ready.beeps = 1 beeps", "sound.ready.beeps = 16 beeps");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_figure_without_an_account_or_a_whole_number_is_refused_naming_it(void)
{
    remove_lines("rhythm.slow.on");
    append("rhythm.slow.on = 500 ms @document\n");
    expect_refused(INDICATION_DECLARATION_ORIGIN, "rhythm.slow.on", NULL);
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "origin"), reason);

    setUp();
    remove_lines("rhythm.slow.on");
    append("rhythm.slow.on = 500 ms\n");
    expect_refused(INDICATION_DECLARATION_ORIGIN, "rhythm.slow.on", NULL);

    setUp();
    edit("rhythm.slow.on = 500 ms @document", "rhythm.slow.on = 12.5 ms @document");
    expect_refused(INDICATION_DECLARATION_NOT_WHOLE, "rhythm.slow.on", "12.5");
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "not a whole number"), reason);

    setUp();
    edit("rhythm.slow.on = 500 ms @document", "rhythm.slow.on = @document");
    expect_refused(INDICATION_DECLARATION_NOT_WHOLE, "rhythm.slow.on", NULL);

    /* A name with no value after its `=`. */
    setUp();
    edit("entry.ready.rank = 2\n", "entry.ready.rank =\n");
    expect_refused(INDICATION_DECLARATION_MALFORMED, "entry.ready.rank", NULL);
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, " at line "), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_malformed_figure_or_line_is_refused_naming_it(void)
{
    append("entry.ready.rank\n");
    expect_refused(INDICATION_DECLARATION_MALFORMED, "entry.ready.rank", NULL);

    setUp();
    edit("rhythm.slow.on = 500 ms @document", "rhythm.slow.on = 500 s @document");
    expect_refused(INDICATION_DECLARATION_UNIT_MISMATCH, "rhythm.slow.on", NULL);

    setUp();
    edit("rhythm.slow.on = 500 ms @document", "rhythm.slow.on = 500 ms @guessed");
    expect_refused(INDICATION_DECLARATION_ORIGIN, "rhythm.slow.on", NULL);

    setUp();
    edit("rhythm.slow.on = 500 ms @document", "rhythm.slow.on = 0 ms @document");
    expect_refused(INDICATION_DECLARATION_OUT_OF_RANGE, "rhythm.slow.on", NULL);

    setUp();
    edit("entry.ready.rank = 2\n", "entry.ready.rank = second\n");
    expect_refused(INDICATION_DECLARATION_NOT_WHOLE, "entry.ready.rank", "second");
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "not a whole number"), reason);
    TEST_ASSERT_NULL_MESSAGE(strstr(reason, "unit"), reason);

    setUp();
    edit("entry.ready.dials = rest\n", "entry.ready.dials = sweep\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_VALUE, "entry.ready.dials", "sweep");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C1: The file firmware/params/indication.declaration names each rhythm and each sound once and gives each condition one entry stating its rank, class (wait, ready, needs-you or disconnect), lit keys, rhythm, sound and dial behaviour, with the six entries, ranks, keys, flash rates and sounds the governing decision states and the dials at rest. The sounds are named from ready, finished, needs you, fault and disconnect, their beep timings declared there, and a test fails when an entry's sound differs from the decision's. It is embedded in the target image and parsed as the other declarations are, and its header comments tell a builder how to edit an entry and what is refused. An empty file, a missing or unknown field, an undefined rhythm or sound name, a name defined twice, an unknown key or class, two entries of one rank, or two sounds with equal beep timings and repeat however they are named is refused naming the fault, each shown by a seeded fault, the build fails on it, and the target does not enter its control path with a refused table. Out of scope: driving indicator or buzzer pins, and dial drive.
static void test_a_refused_table_leaves_the_record_it_was_given(void)
{
    load_shipped();
    const indication_table_t before = table;
    setUp();
    table = before;
    edit("entry.ready.rank = 2\n", "entry.ready.rank = 5\n");
    TEST_ASSERT_FALSE(load_variant());
    TEST_ASSERT_EQUAL_MEMORY(&before, &table, sizeof(table));

    TEST_ASSERT_FALSE(indication_declaration_load(NULL, 4u, &table, &fault));
    TEST_ASSERT_FALSE(indication_declaration_load(shipped, shipped_length, NULL, &fault));
    TEST_ASSERT_FALSE(indication_declaration_load(shipped, shipped_length, &table, NULL));
}

/* ---- C2: one to one with the conditions the firmware can raise ------------- */

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C2: The conditions the firmware can raise are one enumeration. The build fails, naming the condition or entry, for every condition with no entry, every condition with more than one, and every entry naming a condition outside that enumeration. Each of the three is shown by a seeded fault. Out of scope: the behaviour that raises any condition.
static void test_a_condition_with_no_entry_fails_naming_it(void)
{
    for (size_t condition = 0u; condition < (size_t)INDICATION_CONDITION_COUNT; condition++) {
        setUp();
        char prefix[96];
        (void)snprintf(prefix, sizeof(prefix), "entry.%s.", CONDITION_WORD[condition]);
        remove_lines(prefix);
        expect_refused(INDICATION_DECLARATION_CONDITION_WITHOUT_ENTRY, CONDITION_WORD[condition],
                       NULL);
    }
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C2: The conditions the firmware can raise are one enumeration. The build fails, naming the condition or entry, for every condition with no entry, every condition with more than one, and every entry naming a condition outside that enumeration. Each of the three is shown by a seeded fault. Out of scope: the behaviour that raises any condition.
static void test_a_condition_with_more_than_one_entry_fails_naming_it(void)
{
    append("\nentry.ready.rank = 7\n"
           "entry.ready.class = ready\n"
           "entry.ready.keys = ONE\n"
           "entry.ready.rhythm = steady\n"
           "entry.ready.sound = ready\n"
           "entry.ready.dials = rest\n");
    expect_refused(INDICATION_DECLARATION_CONDITION_WITH_TWO_ENTRIES, "ready", NULL);
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "more than one entry"), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C2: The conditions the firmware can raise are one enumeration. The build fails, naming the condition or entry, for every condition with no entry, every condition with more than one, and every entry naming a condition outside that enumeration. Each of the three is shown by a seeded fault. Out of scope: the behaviour that raises any condition.
static void test_an_entry_for_a_condition_the_firmware_cannot_raise_fails_naming_it(void)
{
    append("\nentry.low-water.rank = 7\n"
           "entry.low-water.class = needs-you\n"
           "entry.low-water.keys = ONE\n"
           "entry.low-water.rhythm = fast\n"
           "entry.low-water.sound = needs-you\n"
           "entry.low-water.dials = rest\n");
    expect_refused(INDICATION_DECLARATION_UNKNOWN_CONDITION, "low-water", NULL);
    TEST_ASSERT_NOT_NULL_MESSAGE(strstr(reason, "cannot raise"), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C2: The conditions the firmware can raise are one enumeration. The build fails, naming the condition or entry, for every condition with no entry, every condition with more than one, and every entry naming a condition outside that enumeration. Each of the three is shown by a seeded fault. Out of scope: the behaviour that raises any condition.
static void test_every_condition_of_the_enumeration_has_its_one_entry(void)
{
    load_shipped();
    TEST_ASSERT_EQUAL_UINT32(6u, (uint32_t)INDICATION_CONDITION_COUNT);
    for (size_t a = 0u; a < (size_t)INDICATION_CONDITION_COUNT; a++) {
        TEST_ASSERT_TRUE_MESSAGE(table.entries[a].rank >= 1u, CONDITION_WORD[a]);
        TEST_ASSERT_TRUE_MESSAGE(table.entries[a].keys != 0u, CONDITION_WORD[a]);
        for (size_t b = a + 1u; b < (size_t)INDICATION_CONDITION_COUNT; b++) {
            TEST_ASSERT_NOT_EQUAL(0, strcmp(CONDITION_WORD[a], CONDITION_WORD[b]));
        }
    }
}

/* ---- C3: told apart by the indicators alone -------------------------------- */

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
static void test_two_entries_with_the_same_keys_and_rhythm_fail_naming_the_pair(void)
{
    /* Same keys and rhythm, a different sound: the sound does not tell them apart. */
    edit("entry.load-draws-while-off.keys = PWR, PRG\n", "entry.load-draws-while-off.keys = PWR\n");
    expect_refused(INDICATION_DECLARATION_ENTRIES_ALIKE, "load-power-not-confirmed",
                   "load-draws-while-off");

    /* Same keys and rhythm, a different class: the class does not either. */
    setUp();
    edit("entry.ready.rhythm = steady\n", "entry.ready.rhythm = slow\n");
    expect_refused(INDICATION_DECLARATION_ENTRIES_ALIKE, "checking-or-retrying", "ready");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
static void test_differently_named_rhythms_with_equal_timings_fail_naming_the_pair(void)
{
    append("rhythm.urgent.on = 125 ms @estimated the fast flash again under another name\n"
           "rhythm.urgent.off = 125 ms @estimated the fast flash again under another name\n");
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = PWR\n");
    edit("entry.checks-cannot-run.rhythm = fast\n", "entry.checks-cannot-run.rhythm = urgent\n");
    expect_refused(INDICATION_DECLARATION_ENTRIES_ALIKE, "load-power-not-confirmed",
                   "checks-cannot-run");

    /* Two steady rhythms look the same whatever their on time is called. */
    setUp();
    append("rhythm.lit.on = 300 ms @estimated steady under another name\n"
           "rhythm.lit.off = 0 ms @estimated steady under another name\n");
    edit("entry.checking-or-retrying.rhythm = slow\n", "entry.checking-or-retrying.rhythm = lit\n");
    expect_refused(INDICATION_DECLARATION_ENTRIES_ALIKE, "checking-or-retrying", "ready");
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
static void test_entries_differing_only_in_timing_are_told_apart(void)
{
    /* The same key, the off time alone different: admitted. */
    append("rhythm.stutter.on = 125 ms @estimated the fast flash with a longer gap\n"
           "rhythm.stutter.off = 250 ms @estimated the fast flash with a longer gap\n");
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = PWR\n");
    edit("entry.checks-cannot-run.rhythm = fast\n", "entry.checks-cannot-run.rhythm = stutter\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);

    /* The same timing, the keys alone different: admitted. */
    setUp();
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = PWR, ONE\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
static void test_an_entry_outside_disconnect_lighting_every_key_fails_naming_it(void)
{
    edit("entry.load-draws-while-off.keys = PWR, PRG\n",
         "entry.load-draws-while-off.keys = PWR, MAN, ONE, TWO, PRG\n");
    edit("entry.load-draws-while-off.rhythm = fast\n", "entry.load-draws-while-off.rhythm = slow\n");
    expect_refused(INDICATION_DECLARATION_ALL_KEYS_OUTSIDE_DISCONNECT, "load-draws-while-off",
                   NULL);

    /* The disconnect class may: the shipped table already has it do so. */
    setUp();
    load_shipped();
    TEST_ASSERT_EQUAL_HEX32(ALL_KEYS, entry_of(INDICATION_CONDITION_CONTACT_WELDED)->keys);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C3: A build check compares every pair of entries by the keys they light and the actual on and off timings, not by rhythm or condition names and not by sound, and fails naming the pair when they match, including two differently named rhythms with equal timings. It also fails when an entry outside the disconnect class lights all keys. The check serves the operator of PER-OPERATOR-001, who runs the machine from its panel alone with no display and is told whether it is waiting, retrying or needs them (JRN-OPERATE-INTERFACE-001 extensions 1b and 2b), so no two conditions may look the same on the keys; and the builder of PER-BUILDER-001, who edits the table and is stopped by the build from making two look the same. Out of scope: whether a person finds two different timings easy to distinguish.
static void test_every_two_shipped_entries_differ_on_the_keys(void)
{
    load_shipped();
    for (size_t a = 0u; a < (size_t)INDICATION_CONDITION_COUNT; a++) {
        for (size_t b = a + 1u; b < (size_t)INDICATION_CONDITION_COUNT; b++) {
            const indication_rhythm_t *ra = rhythm_of((indication_condition_t)a);
            const indication_rhythm_t *rb = rhythm_of((indication_condition_t)b);
            const bool both_steady = ra->off_ms == 0u && rb->off_ms == 0u;
            const bool same_timing =
                both_steady || (ra->on_ms == rb->on_ms && ra->off_ms == rb->off_ms);
            TEST_ASSERT_FALSE_MESSAGE(table.entries[a].keys == table.entries[b].keys &&
                                          same_timing,
                                      CONDITION_WORD[b]);
        }
    }
}

/* ---- C4: the highest-ranked active condition alone sets what is shown ------ */

/* What the entry of `condition` says should be shown, straight from the table. */
static void expect_shown_as(const indication_showing_t *showing, indication_condition_t condition)
{
    const indication_entry_t *entry = entry_of(condition);
    const indication_rhythm_t *rhythm = rhythm_of(condition);
    TEST_ASSERT_TRUE(showing->shown);
    TEST_ASSERT_EQUAL_STRING(CONDITION_WORD[condition], CONDITION_WORD[showing->condition]);
    TEST_ASSERT_EQUAL_HEX32(entry->keys, showing->keys);
    TEST_ASSERT_EQUAL_UINT32(rhythm->on_ms, showing->on_ms);
    TEST_ASSERT_EQUAL_UINT32(rhythm->off_ms, showing->off_ms);
    TEST_ASSERT_EQUAL(entry->sounds, showing->sounds);
    if (entry->sounds) {
        TEST_ASSERT_EQUAL_INT((int)entry->sound, (int)showing->sound_id);
        TEST_ASSERT_EQUAL_MEMORY(&table.sounds[entry->sound], &showing->sound,
                                 sizeof(showing->sound));
    }
    TEST_ASSERT_EQUAL_INT((int)entry->dials, (int)showing->dials);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C4: For every set of active conditions the lookup returns the keys, rhythm, sound and dial behaviour of the highest-ranked one alone, unblended, and nothing lit or sounding for an empty set. No source file holds lights, sound or dial behaviour for any condition: a test changes an entry in the declaration only and the lookup returns the changed showing with no code edit. Out of scope: timing the pattern onto pins, silencing, and latching a welded contact.
static void test_every_set_of_active_conditions_shows_its_highest_ranked_alone(void)
{
    load_shipped();
    const unsigned sets = 1u << (unsigned)INDICATION_CONDITION_COUNT;
    for (unsigned set = 1u; set < sets; set++) {
        bool active[INDICATION_CONDITION_COUNT];
        size_t owner = (size_t)INDICATION_CONDITION_COUNT;
        for (size_t c = 0u; c < (size_t)INDICATION_CONDITION_COUNT; c++) {
            active[c] = (set & (1u << c)) != 0u;
            if (active[c] && (owner == (size_t)INDICATION_CONDITION_COUNT ||
                              DECIDED[c].rank > DECIDED[owner].rank)) {
                owner = c;
            }
        }
        indication_showing_t showing;
        TEST_ASSERT_TRUE(indication_show(&table, active, &showing));
        expect_shown_as(&showing, DECIDED[owner].condition);
    }
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C4: For every set of active conditions the lookup returns the keys, rhythm, sound and dial behaviour of the highest-ranked one alone, unblended, and nothing lit or sounding for an empty set. No source file holds lights, sound or dial behaviour for any condition: a test changes an entry in the declaration only and the lookup returns the changed showing with no code edit. Out of scope: timing the pattern onto pins, silencing, and latching a welded contact.
static void test_two_active_conditions_are_not_blended(void)
{
    load_shipped();
    bool active[INDICATION_CONDITION_COUNT] = {false};
    active[INDICATION_CONDITION_CHECKS_CANNOT_RUN] = true;
    active[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF] = true;
    indication_showing_t showing;
    TEST_ASSERT_TRUE(indication_show(&table, active, &showing));
    /* PWR and PRG, not PWR, MAN and PRG; the fault sound, not needs-you. */
    TEST_ASSERT_EQUAL_HEX32(KEY(PWR) | KEY(PRG), showing.keys);
    TEST_ASSERT_TRUE(showing.sounds);
    TEST_ASSERT_EQUAL_STRING("fault", SOUND_WORD[showing.sound_id]);

    active[INDICATION_CONDITION_READY] = true;
    active[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF] = false;
    TEST_ASSERT_TRUE(indication_show(&table, active, &showing));
    /* Checks cannot run outranks ready: fast, not steady. */
    TEST_ASSERT_EQUAL_HEX32(KEY(PWR) | KEY(MAN), showing.keys);
    TEST_ASSERT_EQUAL_UINT32(125u, showing.off_ms);
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C4: For every set of active conditions the lookup returns the keys, rhythm, sound and dial behaviour of the highest-ranked one alone, unblended, and nothing lit or sounding for an empty set. No source file holds lights, sound or dial behaviour for any condition: a test changes an entry in the declaration only and the lookup returns the changed showing with no code edit. Out of scope: timing the pattern onto pins, silencing, and latching a welded contact.
static void test_no_active_condition_shows_nothing(void)
{
    load_shipped();
    const bool active[INDICATION_CONDITION_COUNT] = {false};
    indication_showing_t showing;
    memset(&showing, 0xA5, sizeof(showing));
    TEST_ASSERT_TRUE(indication_show(&table, active, &showing));
    TEST_ASSERT_FALSE(showing.shown);
    TEST_ASSERT_EQUAL_HEX32(0u, showing.keys);
    TEST_ASSERT_FALSE(showing.sounds);
    TEST_ASSERT_EQUAL_INT((int)INDICATION_DIALS_REST, (int)showing.dials);

    TEST_ASSERT_FALSE(indication_show(NULL, active, &showing));
    TEST_ASSERT_FALSE(indication_show(&table, NULL, &showing));
    TEST_ASSERT_FALSE(indication_show(&table, active, NULL));
}

/// SOL-FW-CONDITIONS-SHOWN-FROM-ONE-DECLARED-INDICATION-TABLE.C4: For every set of active conditions the lookup returns the keys, rhythm, sound and dial behaviour of the highest-ranked one alone, unblended, and nothing lit or sounding for an empty set. No source file holds lights, sound or dial behaviour for any condition: a test changes an entry in the declaration only and the lookup returns the changed showing with no code edit. Out of scope: timing the pattern onto pins, silencing, and latching a welded contact.
static void test_an_entry_changed_in_the_declaration_alone_changes_what_is_shown(void)
{
    /* Keys, rhythm and sound of one entry changed, and two ranks exchanged. */
    edit("entry.checks-cannot-run.keys = PWR, MAN\n", "entry.checks-cannot-run.keys = ONE, TWO\n");
    edit("entry.checks-cannot-run.rhythm = fast\n", "entry.checks-cannot-run.rhythm = slow\n");
    edit("entry.checks-cannot-run.sound = needs-you\n", "entry.checks-cannot-run.sound = finished\n");
    edit("entry.ready.rank = 2\n", "entry.ready.rank = 3\n");
    edit("entry.load-power-not-confirmed.rank = 3\n", "entry.load-power-not-confirmed.rank = 2\n");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);

    bool active[INDICATION_CONDITION_COUNT] = {false};
    active[INDICATION_CONDITION_CHECKS_CANNOT_RUN] = true;
    indication_showing_t showing;
    TEST_ASSERT_TRUE(indication_show(&table, active, &showing));
    TEST_ASSERT_EQUAL_HEX32(KEY(ONE) | KEY(TWO), showing.keys);
    TEST_ASSERT_EQUAL_UINT32(500u, showing.on_ms);
    TEST_ASSERT_EQUAL_UINT32(500u, showing.off_ms);
    TEST_ASSERT_TRUE(showing.sounds);
    TEST_ASSERT_EQUAL_STRING("finished", SOUND_WORD[showing.sound_id]);

    active[INDICATION_CONDITION_CHECKS_CANNOT_RUN] = false;
    active[INDICATION_CONDITION_READY] = true;
    active[INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED] = true;
    TEST_ASSERT_TRUE(indication_show(&table, active, &showing));
    TEST_ASSERT_EQUAL_STRING("ready", CONDITION_WORD[showing.condition]);
    TEST_ASSERT_EQUAL_UINT32(0u, showing.off_ms);

    /* A changed sound timing reaches what is shown with the entry that names it. */
    setUp();
    edit("sound.disconnect.on = 125 ms", "sound.disconnect.on = 200 ms");
    TEST_ASSERT_TRUE_MESSAGE(load_variant(), reason);
    bool welded[INDICATION_CONDITION_COUNT] = {false};
    welded[INDICATION_CONDITION_CONTACT_WELDED] = true;
    TEST_ASSERT_TRUE(indication_show(&table, welded, &showing));
    TEST_ASSERT_EQUAL_UINT32(200u, showing.sound.on_ms);
    TEST_ASSERT_EQUAL_INT((int)INDICATION_REPEAT_REPEATING, (int)showing.sound.repeat);
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_the_shipped_table_is_admitted_or_the_build_fails_printing_why);
    RUN_TEST(test_the_six_entries_are_the_decisions_field_by_field);
    RUN_TEST(test_an_entry_whose_sound_differs_from_the_decision_is_noticed);
    RUN_TEST(test_the_five_sounds_are_declared_with_their_beep_timings_and_differ);
    RUN_TEST(test_an_empty_table_is_refused);
    RUN_TEST(test_a_missing_field_is_refused_naming_it);
    RUN_TEST(test_a_missing_field_of_the_longest_rhythm_name_is_still_named);
    RUN_TEST(test_an_unknown_field_is_refused_naming_it);
    RUN_TEST(test_an_undefined_rhythm_or_sound_name_is_refused_naming_it);
    RUN_TEST(test_a_name_defined_twice_is_refused_naming_it);
    RUN_TEST(test_an_unknown_key_or_class_is_refused_naming_it);
    RUN_TEST(test_two_entries_of_one_rank_are_refused_naming_both);
    RUN_TEST(test_two_sounds_with_equal_beep_timings_and_repeat_are_refused_naming_both);
    RUN_TEST(test_two_sounds_heard_alike_are_refused_whatever_their_fields);
    RUN_TEST(test_too_many_rhythms_are_refused_naming_the_first_over);
    RUN_TEST(test_a_name_longer_than_the_table_admits_is_refused_naming_its_line);
    RUN_TEST(test_a_rank_or_beep_count_outside_its_range_is_refused_naming_it);
    RUN_TEST(test_a_figure_without_an_account_or_a_whole_number_is_refused_naming_it);
    RUN_TEST(test_a_malformed_figure_or_line_is_refused_naming_it);
    RUN_TEST(test_a_refused_table_leaves_the_record_it_was_given);
    RUN_TEST(test_a_condition_with_no_entry_fails_naming_it);
    RUN_TEST(test_a_condition_with_more_than_one_entry_fails_naming_it);
    RUN_TEST(test_an_entry_for_a_condition_the_firmware_cannot_raise_fails_naming_it);
    RUN_TEST(test_every_condition_of_the_enumeration_has_its_one_entry);
    RUN_TEST(test_two_entries_with_the_same_keys_and_rhythm_fail_naming_the_pair);
    RUN_TEST(test_differently_named_rhythms_with_equal_timings_fail_naming_the_pair);
    RUN_TEST(test_entries_differing_only_in_timing_are_told_apart);
    RUN_TEST(test_an_entry_outside_disconnect_lighting_every_key_fails_naming_it);
    RUN_TEST(test_every_two_shipped_entries_differ_on_the_keys);
    RUN_TEST(test_every_set_of_active_conditions_shows_its_highest_ranked_alone);
    RUN_TEST(test_two_active_conditions_are_not_blended);
    RUN_TEST(test_no_active_condition_shows_nothing);
    RUN_TEST(test_an_entry_changed_in_the_declaration_alone_changes_what_is_shown);
    return UNITY_END();
}
