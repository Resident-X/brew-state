/*
 * Target entry point.
 *
 * It brings the peripherals up through the implementation's own bring-up call,
 * takes the parameter description the artefact carries and turns it into a
 * parameter record, hands that record to the control-logic entry path so the
 * state estimator behind it reconstructs from the same figures, and then runs
 * the machine's switch-on step. The control logic it calls is compiled from the same sources,
 * unchanged: the only difference between this build and the host build is
 * which implementation of the seam is linked behind it.
 *
 * The limits declaration the artefact carries travels beside the description
 * and is read the same way. It says what a reading off this machine may
 * plausibly be and how long the reconstruction may run without one, which is a
 * fact about a machine and its sensors rather than about the software, so it
 * belongs to the machine the description names and comes up with it.
 *
 * The tolerance declaration travels the same way and answers a different kind
 * of question. It is not a statement about this machine at all: it says how far
 * from the temperature it was asked for a delivery may sit before the cup is no
 * longer the one that was ordered, which reads the same whatever the water was
 * heated in. It is carried because the control path is given the band rather
 * than compiling it in, and because there is no filesystem here to open it from.
 *
 * The pump trim declaration travels the same way again, and answers yet another
 * kind of question: how hard DEC-CORRECTION-KEEPS-THE-ACCOUNT's trim leans on
 * the gap between a course's commanded rate and what the flow seam reports.
 * Like the tolerance it is not a statement about this machine, and unlike it,
 * it is not a statement about the drink either -- it is the design's own
 * control-tuning policy, on exactly the footing the steam side's own
 * declaration already is. It is carried for the same want of a filesystem, and
 * control_init refuses to come up without it on exactly the terms it refuses
 * without the band.
 *
 * The indication table travels the same way and is of another kind again: it
 * says how each condition the firmware can raise is shown on the panel. The
 * switch-on step shows its conditions from it, and a machine that cannot show its conditions
 * is not brought up, so a refused table stops the machine here as a refused
 * description does, before the control path starts.
 *
 * All five are read through their own loaders rather than through readers
 * written for the target. A second parser accepts a slightly different language
 * sooner or later -- a whitespace rule, an annotation quietly skipped -- and
 * then the machine is running numbers the host tier never saw, out of a file
 * both claim to read. One parser cannot disagree with itself.
 */
#include "control.h"
#include "delivery_tolerance.h"
#include "estimator_limits.h"
#include "hw_stm32.h"
#include "indication_declaration.h"
#include "plant_model.h"
#include "pump_trim_declaration.h"
#include "reference_description.h"
#include "reference_indication.h"
#include "reference_limits.h"
#include "reference_pump_trim.h"
#include "reference_tolerance.h"
#include "switch_on.h"

int main(void)
{
    control_state_t state;
    plant_parameters_t parameters;
    plant_parameter_budget_t budget;
    plant_parameter_error_t description_fault;
    estimator_limits_t limits;
    estimator_limits_error_t limits_fault;
    delivery_tolerance_t tolerance;
    delivery_tolerance_error_t tolerance_fault;
    pump_trim_declaration_t pump_trim;
    pump_trim_declaration_error_t pump_trim_fault;
    /* Static rather than on the stack: the table is the largest record here. */
    static indication_table_t indication;
    indication_declaration_error_t indication_fault;

    if (!hw_stm32_init()) {
        /*
         * Nothing can be driven safely without the peripherals the seam needs,
         * so stop here rather than run the control path against uninitialised
         * hardware.
         */
        for (;;) {
        }
    }

    if (!plant_parameters_load(reference_description, reference_description_length, &parameters,
                               &description_fault) ||
        !plant_parameter_budget_load(reference_description, reference_description_length, &budget,
                                     &description_fault)) {
        /*
         * The description this artefact carries is not one the loader accepts,
         * so there is no model of this machine. Stop rather than continue on
         * whatever a partly-filled record happens to hold: a machine running
         * against coefficients nobody supplied is one whose predictions mean
         * nothing, and it has no symptom that distinguishes it from a machine
         * whose model is merely wrong. The same text is read a second time for
         * what it says those coefficients may be wrong by, and a failure of
         * either stops here: a description whose figures load and whose
         * uncertainty does not is one the loop would command a target against a
         * margin sized by nothing. What the machine should do about being left
         * without a model, beyond not proceeding, is a fault-response concern
         * answered elsewhere.
         */
        for (;;) {
        }
    }

    if (!estimator_limits_load(reference_limits, reference_limits_length, &limits,
                               &limits_fault)) {
        /*
         * The limits declaration this artefact carries is not one the loader
         * accepts, so nothing says which readings this machine's sensors could
         * plausibly have produced. Stop for the same reason a refused
         * description stops the machine: the estimator would correct against
         * whatever a disconnected or shorted channel reports, which drags the
         * reconstruction toward a state the machine cannot be in, and the
         * result is a prediction that means nothing while looking exactly like
         * a machine that has merely drifted. Continuing on a partly-filled
         * record would be worse still -- bounds nobody supplied, believed as
         * though somebody had. What the machine should do about being left
         * without them, beyond not proceeding, is a fault-response concern
         * answered elsewhere.
         */
        for (;;) {
        }
    }

    if (!delivery_tolerance_load(reference_tolerance, reference_tolerance_length, &tolerance,
                                 &tolerance_fault)) {
        /*
         * The tolerance declaration this artefact carries is not one the loader
         * accepts, so nothing says how close to the temperature it was asked for
         * a delivery has to be. Stop for the same reason a refused description
         * or refused bounds stop the machine, though what goes wrong is of
         * another kind: a band nothing declared is not a wide band, it is a
         * criterion nothing holds a delivery to. The loop would drive, the
         * machine would make coffee, and every cup would be within tolerance
         * because there is no tolerance to be outside of -- a claim that reads
         * as success from every direction and rests on nothing. Continuing on a
         * partly-filled record would be the same failure wearing a number:
         * a band nobody supplied, held to as though somebody had. What the
         * machine should do about being left without one, beyond not proceeding,
         * is a fault-response concern answered elsewhere.
         */
        for (;;) {
        }
    }

    if (!pump_trim_declaration_load(reference_pump_trim, reference_pump_trim_length, &pump_trim,
                                    &pump_trim_fault)) {
        /*
         * The pump trim declaration this artefact carries is not one the
         * loader accepts, so nothing says how hard the trim is to lean on a
         * rate gap. Stop for the same reason the other three refusals stop
         * the machine: proceeding on a partly-filled record would command a
         * pump correction against gains nobody supplied, believed as though
         * somebody had -- and unlike the other three, control_init itself
         * would refuse to come up on a null record here, so continuing past
         * this refusal and handing the loop nothing would only move where the
         * machine stops rather than avoid it. What the machine should do
         * about being left without a trim, beyond not proceeding, is a
         * fault-response concern answered elsewhere.
         */
        for (;;) {
        }
    }

    if (!indication_declaration_load(reference_indication, reference_indication_length,
                                     &indication, &indication_fault)) {
        /*
         * The indication table this artefact carries is not one the loader
         * accepts: it is malformed, it does not give each condition the
         * firmware can raise exactly one entry, or two of its entries look the
         * same on the keys. A machine run on it could show a condition as
         * nothing, or as another condition, and the operator has no display to
         * tell otherwise. Stop before the control path starts rather than run
         * a machine whose state cannot be told from its panel.
         */
        for (;;) {
        }
    }

    /*
     * All four records go in through the control path rather than reaching the
     * estimator by a route of their own, so the machine drives from the same
     * description, the same bounds, the same band and the same trim it was
     * verified against.
     */
    if (!control_init(&state, &parameters, &budget, &limits, &tolerance, &pump_trim)) {
        /*
         * The control path refused what it was given. The switch-on step does
         * not consult the control state, so stop before it: every load stays
         * commanded off and no proof of life is ever produced.
         */
        for (;;) {
        }
    }

    /*
     * The machine comes up in standby and the switch-on step is the whole loop:
     * it alone writes the load outputs and produces the proof of life. Nothing
     * holds a delivery target, so the delivery control step, whose idle path
     * commands every output off, is not run beside it.
     */
    static switch_on_t machine;
    switch_on_init(&machine, &indication);

    for (;;) {
        if (switch_on_due(&machine)) {
            switch_on_step(&machine);
        }
    }
}
