from __future__ import annotations

import math
import os
from typing import Dict, List, Tuple

from ortools.sat.python import cp_model
from schemas.schedule import ScheduleRequest, ScheduleEntry, Group, Subject

# Constantes de tiempo
MINUTES_PER_BLOCK = 90
START_MINUTE = 420  # 07:00
DAYS_MAP = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"]
DAYS_COUNT = 5

MORNING_START_MIN = 420
MORNING_END_MIN = 780
AFTERNOON_START_MIN = 780
AFTERNOON_END_MIN = 1140

# Tiempo límite alto para asegurar que explore todas las combinaciones de fragmentos
DEFAULT_TOTAL_TIME_LIMIT_S = 1800 

def _normalize_shift(shift: str) -> str:
    s = (shift or "").strip().upper()
    if s in {"MORNING", "MATUTINO", "AM"}: return "MORNING"
    if s in {"AFTERNOON", "EVENING", "VESPERTINO", "PM", "TARDE"}: return "AFTERNOON"
    return "MORNING"

def _shift_slot_window(slots_per_day: int, shift: str) -> Tuple[int, int]:
    shift = _normalize_shift(shift)
    # OPTIMIZACIÓN HUMANA: Damos 1 bloque (90 min) de margen de maniobra 
    # para que el solver pueda "empujar" clases si es estrictamente necesario.
    if shift == "MORNING":
        start_min, end_min = MORNING_START_MIN, MORNING_END_MIN + 90
    else:
        start_min, end_min = AFTERNOON_START_MIN - 90, AFTERNOON_END_MIN

    start_slot = max(0, min(slots_per_day, (start_min - START_MINUTE) // MINUTES_PER_BLOCK))
    end_slot = max(0, min(slots_per_day, (end_min - START_MINUTE) // MINUTES_PER_BLOCK))
    return start_slot, end_slot

def _valid_starts_for_shift(slots_per_day: int, duration_slots: int, shift: str) -> List[int]:
    start_slot, end_slot = _shift_slot_window(slots_per_day, shift)
    valid = []
    for d in range(DAYS_COUNT):
        for s in range(start_slot, end_slot - duration_slots + 1):
            valid.append(d * slots_per_day + s)
    return valid

def _configure_solver(solver: cp_model.CpSolver, time_limit_s: float) -> None:
    solver.parameters.max_time_in_seconds = float(time_limit_s)
    solver.parameters.num_search_workers = os.cpu_count() or 4
    solver.parameters.log_search_progress = True
    # Priorizar encontrar cualquier solución factible antes de optimizar
    solver.parameters.search_branching = cp_model.PORTFOLIO_SEARCH

def _solve_for_groups(data: ScheduleRequest, groups: List[Group], time_limit_s: float) -> Dict:
    if not groups: return {"status": "success", "schedule": [], "unassigned_count": 0}

    model = cp_model.CpModel()
    room_id_to_index = {r.id: i for i, r in enumerate(data.rooms)}
    room_lookup = {i: r for i, r in enumerate(data.rooms)}
    lab_indices = [i for i, r in enumerate(data.rooms) if r.is_lab]
    classroom_indices = [i for i, r in enumerate(data.rooms) if not r.is_lab]
    total_rooms = len(data.rooms)
    
    intervals_per_group: Dict[str, List[cp_model.IntervalVar]] = {g.id: [] for g in groups}
    x_intervals_all, y_intervals_all, is_present_vars, tasks = [], [], [], []
    forced_unassigned = 0

    for group in groups:
        shift = _normalize_shift(group.shift)
        for subject in group.subjects:
            # Calculamos cuántos bloques de 90 minutos requiere la materia en total
            total_required_blocks = max(1, math.ceil(subject.weekly_hours * 60 / MINUTES_PER_BLOCK))
            
            # PARADOJA DE BLOQUES RESUELTA:
            # En lugar de decidir si es 2+2 o 1+1+1+1, creamos bloques individuales de 1 unidad (90 min).
            # Esto permite al solver poner cada bloque en el salón y hora que encuentre libre.
            # Los laboratorios se mantienen en un solo bloque largo porque físicamente no se pueden partir.
            if subject.is_lab:
                durations = [total_required_blocks]
            else:
                durations = [1] * total_required_blocks
            
            for s_idx, duration in enumerate(durations):
                suffix = f"{group.id}_{subject.id}_{s_idx}"
                valid_starts = _valid_starts_for_shift(data.slots_per_day, duration, shift)
                
                if not valid_starts:
                    forced_unassigned += 1
                    continue

                is_present = model.NewBoolVar(f"pres_{suffix}")
                is_present_vars.append(is_present)
                
                start_var = model.NewIntVarFromDomain(cp_model.Domain.FromValues(valid_starts), f"start_{suffix}")
                end_var = model.NewIntVar(0, DAYS_COUNT * data.slots_per_day, f"end_{suffix}")

                x_int = model.NewOptionalIntervalVar(start_var, duration, end_var, is_present, f"x_{suffix}")
                intervals_per_group[group.id].append(x_int)
                x_intervals_all.append(x_int)

                room_domain = [room_id_to_index[rid] for rid in subject.allowed_room_ids if rid in room_id_to_index] if subject.allowed_room_ids else (lab_indices if subject.is_lab else classroom_indices)
                
                if not room_domain:
                    model.Add(is_present == 0)
                    forced_unassigned += 1
                    continue

                room_var = model.NewIntVarFromDomain(cp_model.Domain.FromValues(room_domain), f"room_{suffix}")
                y_end = model.NewIntVar(1, total_rooms, f"yend_{suffix}")
                model.Add(y_end == room_var + 1)
                y_int = model.NewOptionalIntervalVar(room_var, 1, y_end, is_present, f"y_{suffix}")
                y_intervals_all.append(y_int)

                tasks.append({
                    "subject_id": subject.id, "start": start_var, "room": room_var, 
                    "is_present": is_present, "is_lab": subject.is_lab, "duration": duration
                })

    # Restricciones de colisión
    for group_id, ints in intervals_per_group.items(): 
        if len(ints) > 1: model.AddNoOverlap(ints)
    if x_intervals_all: model.AddNoOverlap2D(x_intervals_all, y_intervals_all)

    # Prioridad absoluta: Maximizar la cantidad de fragmentos asignados
    model.Maximize(sum(is_present_vars))
    
    solver = cp_model.CpSolver()
    _configure_solver(solver, time_limit_s)
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": "error", "message": f"Inviable en {groups[0].shift}"}

    schedule = []
    assigned_count = 0
    for t in tasks:
        if solver.Value(t["is_present"]):
            assigned_count += 1
            s = solver.Value(t["start"])
            r_idx = solver.Value(t["room"])
            day_idx = min(s // data.slots_per_day, len(DAYS_MAP)-1)
            start_min = START_MINUTE + (s % data.slots_per_day) * MINUTES_PER_BLOCK
            
            schedule.append(ScheduleEntry(
                class_id=t["subject_id"], day=DAYS_MAP[day_idx],
                start_time=start_min, end_time=start_min + t["duration"] * MINUTES_PER_BLOCK,
                room_id=room_lookup[r_idx].id, is_lab=t["is_lab"]
            ))

    return {"status": "success", "schedule": schedule, "unassigned_count": (len(tasks) - assigned_count) + forced_unassigned}

def generate_schedule_service(data: ScheduleRequest):
    groups_m = [g for g in data.groups if _normalize_shift(g.shift) == "MORNING"]
    groups_a = [g for g in data.groups if _normalize_shift(g.shift) == "AFTERNOON"]
    
    total_g = max(1, len(data.groups))
    t_m = DEFAULT_TOTAL_TIME_LIMIT_S * (len(groups_m) / total_g)
    t_a = DEFAULT_TOTAL_TIME_LIMIT_S * (len(groups_a) / total_g)

    res_m = _solve_for_groups(data, groups_m, t_m)
    if res_m["status"] != "success": return res_m
    
    res_a = _solve_for_groups(data, groups_a, t_a)
    if res_a["status"] != "success": return res_a

    return {
        "status": "success", 
        "schedule": res_m["schedule"] + res_a["schedule"], 
        "unassigned_count": res_m["unassigned_count"] + res_a["unassigned_count"]
    }