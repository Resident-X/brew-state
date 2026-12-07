/*
 * The conditions the firmware can raise for the operator to be shown.
 *
 * One enumeration, and the only list of them. How each is shown -- the keys it
 * lights, their rhythm, its sound and what the dials do -- is not here and is
 * not anywhere in the source: it is an entry in the indication table,
 * params/indication.declaration, read by indication_declaration_load. That
 * loader holds the table to this enumeration one to one, so a condition added
 * here without an entry, an entry for a condition that is not here, and a
 * condition given two entries are each refused rather than shown as nothing or
 * as whichever entry happened to be read last.
 *
 * Nothing raises these yet. What raises each, and when it clears, belongs to
 * the behaviour that detects it; this file only names them, so that the table
 * and the code that will raise them agree on what exists.
 */
#ifndef INDICATION_CONDITION_H
#define INDICATION_CONDITION_H

typedef enum {
    /* Not yet ready and nothing is needed of the operator: checking or retrying. */
    INDICATION_CONDITION_CHECKING_OR_RETRYING = 0,
    /* Ready. */
    INDICATION_CONDITION_READY,
    /* Load power was commanded and is not confirmed. */
    INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED,
    /* The switch-on checks cannot run. */
    INDICATION_CONDITION_CHECKS_CANNOT_RUN,
    /* A load draws while it is commanded off. */
    INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF,
    /* The load-power contact is welded. */
    INDICATION_CONDITION_CONTACT_WELDED,
    INDICATION_CONDITION_COUNT
} indication_condition_t;

/*
 * The word each condition is written as in the indication table, in the order
 * the enumeration above declares them. Paired with it by a static assertion in
 * the loader, so a condition added without a word fails the build.
 */
#define INDICATION_CONDITION_WORDS                                                                 \
    {                                                                                              \
        "checking-or-retrying", "ready", "load-power-not-confirmed", "checks-cannot-run",          \
            "load-draws-while-off", "contact-welded"                                               \
    }

#endif /* INDICATION_CONDITION_H */
