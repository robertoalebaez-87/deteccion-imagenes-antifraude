# Requirements Quality Checklist: Scoring Auditable Real/Fake

**Purpose**: Validar completitud, claridad, consistencia y cobertura de los requisitos antes de
descomponer en tareas e implementar.
**Created**: 2026-12-04
**Feature**: [spec.md](../spec.md) · [plan.md](../plan.md)

**Note**: Checklist generado por `/speckit.checklist` a partir del contexto de la feature.
**Review Ownership**: Es un artefacto de revisión de la calidad de los requisitos. Marca `[x]`
solo cuando el revisor determine que el criterio se cumple.
**Marker Semantics**: `[x]` significa criterio revisado y satisfecho para la calidad de los
requisitos; no significa que la implementación esté terminada.

## Requirement Completeness

- [ ] CHK001 Are all prohibited operations (bloqueo/sanción/borrado) explicitly enumerated? [Completeness, Spec §FR-008]
- [ ] CHK002 Are the required audit metadata fields exhaustively listed for every result? [Completeness, Spec §FR-005]
- [ ] CHK003 Are requirements defined for exposing the inference source in both output formats? [Completeness, Spec §FR-006]
- [ ] CHK004 Is the behavior specified when both inference sources are unavailable? [Completeness, Spec Edge Cases]

## Requirement Clarity

- [ ] CHK005 Is "prioriza la revisión humana" quantified with an explicit threshold policy? [Clarity, Spec §FR-004]
- [ ] CHK006 Is the mapping from score to `recommendation` unambiguous? [Clarity, Spec §FR-004]
- [ ] CHK007 Is "baja confiabilidad" defined with a measurable criterion? [Clarity, Spec §Clarifications]
- [ ] CHK008 Are the supported image formats explicitly enumerated? [Clarity, Spec §FR-001]

## Requirement Consistency

- [ ] CHK009 Do the score-range requirements agree across FR-003, SC-003 and the data model? [Consistency]
- [ ] CHK010 Do the retention requirements agree between FR-005 and `Configuracion`? [Consistency]
- [ ] CHK011 Is the `source` field named and used consistently across spec, plan, model and contract? [Consistency]

## Acceptance Criteria Quality

- [ ] CHK012 Is the ≥90% accuracy criterion measurable with an explicit reference-dataset definition? [Measurability, Spec §SC-004]
- [ ] CHK013 Is the 15-second target measurable with stated hardware/resolution assumptions? [Measurability, Spec §SC-001]
- [ ] CHK014 Can "0 acciones irreversibles" be objectively verified from audit artifacts? [Measurability, Spec §SC-005]

## Scenario Coverage

- [ ] CHK015 Are primary, alternate (fallback) and exception flows all specified? [Coverage]
- [ ] CHK016 Is the duplicate-image scenario defined beyond hashing? [Coverage, Edge Case]
- [ ] CHK017 Are requirements defined for low-confidence / non-person inputs? [Coverage, Spec §Clarifications]

## Edge Case Coverage

- [ ] CHK018 Is behavior defined for corrupt or truncated images? [Edge Case, Spec Edge Cases]
- [ ] CHK019 Is the atomicity guarantee for audit-log writes specified (partial write)? [Gap, Edge Case]
- [ ] CHK020 Is behavior defined when the audit path is not writable? [Gap, Edge Case]

## Non-Functional Requirements

- [ ] CHK021 Are privacy/data-protection requirements defined for images sent to the external fallback? [Gap, Security]
- [ ] CHK022 Are requirements defined for maximum concurrent evaluations and log growth? [Gap, Performance]
- [ ] CHK023 Is offline operation explicitly required and testable? [Coverage, Constraint]

## Dependencies & Assumptions

- [ ] CHK024 Is the `model_version` identification scheme defined (what composes it)? [Gap, Dependency]
- [ ] CHK025 Is the existence/ownership of a labeled reference dataset validated? [Assumption, Spec §SC-004]
- [ ] CHK026 Is the dependency on `HF_TOKEN` and its absence behavior documented? [Dependency, Gap]

## Ambiguities & Conflicts

- [ ] CHK027 Is "imagen no relacionada con personas" detectable without a face detector? [Ambiguity]
- [ ] CHK028 Is "evaluación típica" defined (resolution/hardware) for SC-001? [Ambiguity, Spec §SC-001]

## Notes

- Marca `[x]` solo tras revisar que el criterio de calidad de requisitos se cumple.
- Deja sin marcar lo que aún requiera aclaración o corrección.
- `/speckit.implement` lee los marcadores como puerta y no los modifica.
- `checklists/requirements.md` tiene ciclo propio gestionado por `/speckit.specify` y `/speckit.clarify`.
- Añade hallazgos en línea y enlaza a la evidencia.
