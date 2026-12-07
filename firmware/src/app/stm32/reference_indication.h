/*
 * The indication table this artefact carries.
 *
 * The host tier opens params/indication.declaration from the filesystem; the
 * machine has none, so the bytes travel compiled into the artefact and this is
 * how the entry point reaches them. The array is defined by a file the build
 * generates from the declaration itself, so no copy of how any condition is
 * shown sits in the source tree. Nothing here says what the bytes mean: the
 * indication loader is what turns them into a table, or refuses them.
 */
#ifndef REFERENCE_INDICATION_H
#define REFERENCE_INDICATION_H

#include <stddef.h>

/* Not terminated, and not to be treated as a string: it is the file's bytes. */
extern const char reference_indication[];

extern const size_t reference_indication_length;

#endif /* REFERENCE_INDICATION_H */
