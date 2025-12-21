from schemas.priorities import AllocationRequest, ProfessorResult, AssignedSubject
from typing import List
import random

def run_allocation_algorithm(data: AllocationRequest) -> List[ProfessorResult]:
    # Límite máximo "humano" para comodines (evita cargas de 70h)
    MAX_BACKUP_HOURS = 30.0 

    available_subjects_map = {}
    for sub in data.subjects:
        if sub.name not in available_subjects_map:
            available_subjects_map[sub.name] = []
        available_subjects_map[sub.name].append(sub)

    sorted_professors = sorted(data.professors, key=lambda p: p.priority)

    prof_assignments_map = {
        p.id: {
            "professor_id": p.id,
            "professor_name": p.name,
            "assigned_hours": 0.0,
            "max_hours": p.hours,
            "assignments": [],
            "object": p 
        } 
        for p in sorted_professors
    }

    def try_assign_one_subject(prof_id, specific_subject_name=None):
        p_data = prof_assignments_map[prof_id]
        prof_obj = p_data["object"]
        subjects_to_check = [specific_subject_name] if specific_subject_name else prof_obj.subjects

        for subj_name in subjects_to_check:
            if subj_name in available_subjects_map and available_subjects_map[subj_name]:
                available_groups = available_subjects_map[subj_name]
                random.shuffle(available_groups)
                
                for group in available_groups:
                    # LÓGICA CORREGIDA:
                    current = p_data["assigned_hours"]
                    cost = group.cost
                    target = prof_obj.hours
                    is_base = target > 0

                    if is_base:
                        # Profesor de Base: Su meta es llegar a 'target'.
                        # Si YA llegamos o nos pasamos, paramos.
                        if current >= target:
                            continue
                        # Si NO hemos llegado, tomamos la materia (aunque nos pasemos un poco)
                        # Esto soluciona el problema de "le faltan horas".
                    else:
                        # Profesor Comodín: Su límite es el tope global.
                        if current + cost > MAX_BACKUP_HOURS:
                            continue

                    # Asignar
                    p_data["assignments"].append(AssignedSubject(
                        subject_id=group.id,
                        name=group.name,
                        group=group.groupName,
                        cost=group.cost
                    ))
                    p_data["assigned_hours"] += group.cost
                    available_subjects_map[subj_name].remove(group)
                    return True
        return False

    # FASE 1: Llenar a los de Base (hasta que cumplan su mínimo)
    for prof in sorted_professors:
        if prof.hours > 0:
            keep_assigning = True
            while keep_assigning:
                keep_assigning = False
                if try_assign_one_subject(prof.id):
                    keep_assigning = True

    # FASE 2: Round Robin para Comodines (hasta MAX_BACKUP_HOURS)
    backup_professors = [p for p in sorted_professors if p.hours == 0]
    if backup_professors:
        somebody_got_something = True
        while somebody_got_something:
            somebody_got_something = False
            for prof in backup_professors:
                if try_assign_one_subject(prof.id):
                    somebody_got_something = True

    results = []
    for prof in sorted_professors:
        p_data = prof_assignments_map[prof.id]
        results.append(ProfessorResult(
            professor_id=p_data["professor_id"],
            professor_name=p_data["professor_name"],
            assigned_hours=p_data["assigned_hours"],
            max_hours=p_data["max_hours"],
            assignments=p_data["assignments"]
        ))

    return results