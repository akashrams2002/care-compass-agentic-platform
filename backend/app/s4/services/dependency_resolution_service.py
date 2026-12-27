
from typing import Any

from app.s4.schemas.disruption import DisruptionEvent
from app.s4.schemas.impact import ImpactedEntity, ImpactAssessment


class DependencyResolutionService:
    """
    Resolves entities affected by an operational disruption.

    This initial implementation uses supplied location references
    and dependency records. Actual GIS, S2, S3 and database
    integrations will be provided through adapters later.
    """

    @staticmethod
    def resolve_affected_entities(
        disruption: DisruptionEvent,
        hospital_records: list[dict[str, Any]],
        shipment_records: list[dict[str, Any]],
        patient_dependencies: list[dict[str, Any]],
    ) -> ImpactAssessment:

        affected_locations = set(disruption.location_references)

        impacted_hospitals = []
        impacted_shipments = []
        impacted_patients = []

        # Identify hospitals located in affected locations.
        for hospital in hospital_records:
            if hospital.get("location_id") not in affected_locations:
                continue

            impacted_hospitals.append(
                ImpactedEntity(
                    entity_id=str(hospital["hospital_id"]),
                    entity_type="hospital",
                    disruption_id=disruption.disruption_id,
                    impact_description="Hospital is located in an affected area.",
                    source_id=hospital.get("source_id"),
                    source_system=hospital.get("source_system"),
                    dependency_reference=hospital.get("location_id"),
                )
            )

        # Identify shipments travelling through affected locations.
        for shipment in shipment_records:
            route_locations = set(
                shipment.get("route_location_ids", [])
            )

            affected_route = route_locations.intersection(
                affected_locations
            )

            if not affected_route:
                continue

            impacted_shipments.append(
                ImpactedEntity(
                    entity_id=str(shipment["shipment_id"]),
                    entity_type="shipment",
                    disruption_id=disruption.disruption_id,
                    impact_description="Shipment route intersects an affected location.",
                    source_id=shipment.get("source_id"),
                    source_system=shipment.get("source_system"),
                    dependency_reference=", ".join(
                        sorted(affected_route)
                    ),
                )
            )

        # Identify patients through supplied dependency records.
        impacted_hospital_ids = {
            entity.entity_id
            for entity in impacted_hospitals
        }

        impacted_shipment_ids = {
            entity.entity_id
            for entity in impacted_shipments
        }

        for dependency in patient_dependencies:
            linked_hospital = dependency.get("hospital_id")
            linked_shipment = dependency.get("shipment_id")

            if (
                str(linked_hospital) not in impacted_hospital_ids
                and str(linked_shipment) not in impacted_shipment_ids
            ):
                continue

            impacted_patients.append(
                ImpactedEntity(
                    entity_id=str(dependency["patient_id"]),
                    entity_type="patient",
                    disruption_id=disruption.disruption_id,
                    impact_description="Patient has a dependency on an impacted hospital or shipment.",
                    source_id=dependency.get("source_id"),
                    source_system=dependency.get("source_system"),
                    dependency_reference=(
                        f"hospital:{linked_hospital};"
                        f"shipment:{linked_shipment}"
                    ),
                )
            )

        return ImpactAssessment(
            disruption_id=disruption.disruption_id,
            impacted_hospitals=impacted_hospitals,
            impacted_shipments=impacted_shipments,
            impacted_patients=impacted_patients,
        )
