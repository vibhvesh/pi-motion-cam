# v13 browser test results (tests/test_web_v13.py, real Chrome + COCO-SSD, 4 parallel workers)

Counts vary slightly between runs (video plays in real time; the detector gets a few frames/s, fewer when the CPU is loaded). Rows marked info have no pass/fail rule.

| case | result | events |
|---|---|---|
| farm_cow_cross_phone | PASS | {"farm:cattle_entry": 1} |
| farm_cow_twice_desktop | PASS | {"farm:cattle_entry": 2} |
| farm_cattle_toggle_off | PASS | {} |
| farm_touch_draw_phone | PASS | {"equipment:locked": 1, "tamper:moved": 1, "farm:cattle_entry": 1} |
| farm_real_herding | PASS | {"farm:cattle_entry": 6, "farm:human_entry": 1} |
| farm_real_black_herd | PASS | {"farm:cattle_entry": 5} |
| farm_real_people | PASS | {"farm:human_entry": 2} |
| farm_real_thermal_night | PASS | {} |
| farm_real_night_road_cow | PASS | {} |
| farm_real_deer_night | PASS | {"farm:cattle_entry": 1} |
| mod_motion_moving | PASS | {"motion:motion": 2} |
| mod_motion_still | PASS | {} |
| mod_counter | PASS | {"counter:in": 1} |
| mod_zone | PASS | {"zone:intrusion": 1} |
| mod_perimeter | PASS | {"perimeter:tripwire": 1} |
| mod_animal | PASS | {"animal:cow": 1} |
| mod_loiter | PASS | {"loiter:loitering": 3} |
| mod_occupancy | PASS | {"occupancy:over_limit": 1} |
| mod_occupancy_correct_phone | PASS | {} |
| mod_vehicle_both | PASS | {"vehicle:dir_a": 10, "vehicle:dir_b": 7} |
| mod_vehicle_one_way_a | PASS | {"vehicle:dir_a": 8} |
| mod_vehicle_one_way_b | PASS | {"vehicle:dir_b": 6} |
| mod_locked_moved | PASS | {"locked:locked": 1, "locked:moved": 1} |
| mod_locked_missing | PASS | {"locked:locked": 1, "locked:missing": 1} |
| mod_locked_added | PASS | {"locked:locked": 1, "locked:added": 1} |
| mod_locked_quiet | PASS | {"locked:locked": 1} |
| mod_equipment_moved | PASS | {"equipment:locked": 1, "equipment:moved": 1} |
| mod_equipment_missing | PASS | {"equipment:locked": 1, "equipment:missing": 1} |
| mod_equipment_ignores_new | PASS | {"equipment:locked": 1} |
| mod_work_bob | PASS | {"work:work_started": 1, "work:work_summary": 1} |
| mod_work_still | PASS | {} |
| mod_tamper_real | PASS | {"tamper:moved": 3} |
| mod_plates_real | PASS | {} |
| mod_attendance_runs | PASS | {} |
| mod_fall_real | PASS | {} |
| mod_fight_real | PASS | {} |
| presets_phone | PASS | {} |
