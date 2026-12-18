"""Which function area each shared unit goes to: api/<area>/<unit>/. Skills and experiments are assigned by hand
(read one by one, 2026-12-01); method records by rules on their names, with overrides. Writes layout.json."""
import json, re, sys
from pathlib import Path

REPO = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
OUT = Path(__file__).with_name("layout.json")

AREAS = {
    "grasp": "つかむ・放す前の確認（指の当たり、向き合わせ、閉じ方）",
    "carry": "持って運ぶ・置く・放す（移送、置き直し、倒れた瓶の起こし）",
    "cap": "キャップを回す・外す（回す周期、支えたままの回転）",
    "microscope": "顕微鏡への出し入れ・ステージ・撮影の周期",
    "move": "腕の動かし方（下向き、手首の角度、経路、上下、治具への出入り、退避）",
    "contact": "接触を探す・接触で止まる",
    "see": "見る・測る（撮影、三角測量、深度、3D 復元、見分け）",
    "calibrate": "較正（カメラと腕、画像の動き、取り付け角）",
    "models": "外部の AI モデルとその評価",
    "system": "hub の運用と診断（通信、停止、記録）",
    "parts": "印刷する部品の設計",
}

SKILLS = {
    "align-grasp-direction": "grasp", "bring-culture-bottle-front": "carry", "camera-near-flask-preflight": "microscope",
    "carry-reviewed-payload": "carry", "contact-seek": "contact", "empirical-image-calibration": "calibrate",
    "empty-jaw-relief": "move", "flask-cycles": "carry", "flask-level-grasp": "grasp", "flask_grasp_and_lift": "grasp",
    "grasp-from-above": "grasp", "image-directed-payload-tilt": "carry", "inspect-grasp-alignment": "grasp",
    "microscope-imaging-cycle": "microscope", "molmo-er-route": "models", "multiview-snapshot": "see",
    "path_refusal_video": "system", "point-tool-down": "move", "reach-reviewed-fixture-pose": "move",
    "reach-tool-angle": "move", "reconstruct-3d-scene": "see", "review-carried-parts": "see",
    "review-empty-upward-retreat": "move", "review-grasp-contact": "grasp", "reviewed-cap-turn": "cap",
    "reviewed-fixture-contact": "contact", "reviewed-payload-contact-retreat": "carry", "reviewed-vertical-move": "move",
    "right-bottle-from-reviewed-cap": "carry", "run-contact-placement": "carry", "supported-cap-loop": "cap",
    "supported-turn-cycle": "cap", "tabletop_contact": "contact", "verify-public-stop": "system",
    "watch-task-brightness": "see",
}
EXPERIMENTS = {
    "agent_robot_review": "models", "angle_target_api": "move", "bottle_to_front": "carry",
    "bounded_contact_search": "contact", "camera_near_flask": "microscope", "cap_loop_validation": "cap",
    "cap_rotation": "cap", "cartesian_path": "move", "composed_grasp_cycle": "grasp", "contact_seek": "contact",
    "contact_timing_verification": "contact", "decisions_api": "models", "empty_jaw_relief": "move",
    "fast_tool_roll": "move", "finger_contact_review": "grasp", "flask_cycles": "carry", "flask_grasp": "grasp",
    "flask_transfer": "carry", "grasp_alignment": "grasp", "gripper_geometry": "grasp",
    "hub_controller_recovery": "system", "joint6_continuous": "move", "level_jaw_api": "move",
    "microscope_free_space": "microscope", "microscope_imaging_cycle": "microscope", "microscope_stack": "microscope",
    "microscope_to_table": "microscope", "microscope_to_table_20261024": "microscope",
    "microscope_to_table_20261027": "microscope", "molmo_er_grasp": "see", "molmoact_offline": "models",
    "multiview_snapshot": "see", "observed_depth_grasp": "grasp", "path_refusal_video": "system",
    "position_calibration": "calibrate", "rgbd_correspondence": "see", "rpc_diagnostics": "system",
    "spatiallm_scene": "models", "stage_support_review": "microscope", "tool_down_api": "move",
}
METHOD_OVERRIDES = {
    "actual_moving_finger_review": "calibrate", "post_motion_settling": "calibrate", "capture_and_find_api": "see",
    "capture_plan_and_approach": "carry", "measured_grasp_plan_composition": "carry",
    "move_and_plan_grasp_composition": "carry", "reviewed_grasp_sequence": "carry",
    "culture_medium_bottle_front_transfer": "carry", "imaging_request_wait_handoff": "microscope",
    "operator_confirmed_fixture_release": "microscope", "single_view_stage_support_release": "microscope",
    "visual_contact_supported_release": "microscope", "metric_support_envelope_review": "microscope",
    "current_multiview_object_envelope": "microscope", "reviewed_fixture_pose_approach": "microscope",
    "reviewed_payload_pointing_carry": "microscope", "level_jaw_two_view_stage_approach": "microscope",
    "level_jaw_empirical_calibration_20261107": "calibrate", "find_and_prepare_supported_grasp": "cap",
    "finish_and_prepare_next_grasp": "cap", "fitted_reviewed_move_and_capture": "cap",
    "reviewed_grasp_supported_turn_cycle": "cap", "reviewed_bottle_regrasp_rotation": "cap",
    "reviewed_close_empty_recovery": "cap", "reviewed_empty_wrist_reset": "cap", "reviewed_payload_roll": "cap",
    "reviewed_body_axis_placement_recovery": "cap", "rigid_face_level_jaw_compatibility": "cap",
    "saved_mount_frame_triangulation": "cap", "cartesian_native_latency_audit": "cap",
    "detached_cap_and_flask_recovery": "cap", "culture_bottle_top_cap_rotation_practice": "cap",
    "grasp_from_above_reviewed_roll_direction": "grasp",
    "reviewed_move_capture_and_event": "carry", "reviewed_vertical_move": "move",
    "reviewed_motion_import_orchestration": "move", "reviewed_move_and_find_api": "move",
    "runtime_tool_reference_approach": "move", "reviewed_model_plane_fixture_entry": "move",
    "portable_fixture_approach_and_retreat": "move", "portable_fixture_entry": "move",
    "reviewed_fixture_reference_fast_return": "move", "jaw_target_carry_candidates": "carry",
    "paired_transfer_pointing_preview": "carry", "motion_response_diagnostic": "system",
    "release_arm_then_search_apis": "system", "recoverable_session_recorder": "system",
    "source_episode_action_semantics_audit": "models", "render_candidate_route": "see",
    "silhouette_and_size_prior_payload_bound": "see", "conservative_cloud_gap": "see",
    "reviewed_carried_part_identity": "see", "visual_lift": "grasp", "timed_gripper_close": "grasp",
    "triangulate_and_top_grasp": "grasp", "snapshot_with_current_grasp_geometry": "see",
    "camera_near_flask_cap_lift": "microscope", "camera_near_flask_inward_carry": "microscope",
    "camera_near_flask_microscope_preflight": "microscope", "camera_near_flask_visual_tilt": "microscope",
    "cap_supported_broad_face_placement": "carry", "direct_visual_broad_face_release": "carry",
    "reviewed_supported_partial_release": "carry", "reviewed_image_supported_flask_push": "carry",
    "side_only_microscope_flask_stack_20261017": "microscope", "side_only_body_contact_grasp_20261017": "grasp",
    "top_down_body_visual_alignment_20261017": "grasp", "operator_qualified_flask_gripper_roll_20261017": "move",
    "label_depth_plane_orientation": "see", "transparent_flask_base_metrology": "see",
    "multiview_body_direction_review": "see", "object_cap_depth_cell_overlay": "see",
    "observed_finger_target_depth_alignment": "grasp", "task_region_brightness_watch": "see",
    "reviewed_robot_self_depth": "see", "height_preserving_local_image_hover": "calibrate",
    "reviewed_close_with_external_evidence": "grasp", "per_finger_contact_reviewed_cap_grasp": "grasp",
    "one_sided_contact_review_20261017": "grasp", "closed_grip_support_arrival_timing_verification": "contact",
    "reviewed_fixture_proximity_contact": "contact", "native_path_contact_audit": "contact",
    "level_closing_signed_contact_descent": "contact", "reviewed_payload_contact_retreat": "carry",
    "reviewed_deep_cap_bottle_righting": "carry", "claude_remote_control": "system",
    "systemd_microscope_viewer_service": "system", "adopt_existing_arm_backend": "system",
}
RULES = [  # first match on the method's name
    ("models", r"molmo|spatiallm|decisions_api"),
    ("system", r"transport|connection|public_stop|inspect_connection"),
    ("calibrate", r"calibration|image_motion"),
    ("microscope", r"microscope|stage_"),
    ("cap", r"cap_rotation|cap_turn|cap_loop|turn_cycle|turn_and|supported_turn"),
    ("contact", r"contact_seek|contact_search|contact_descent"),
    ("carry", r"transfer|carry|placement|release|righting|dispatcher|review_bridge|flask_cycles|regrasp"),
    ("move", r"tool_roll|roll|angle|angular|downward|_path|vertical|fixture|retreat|withdrawal|back_inside|"
             r"joint_bounds|jaw_relief|wrist|cartesian|level_closing"),
    ("see", r"snapshot|capture|triangulat|depth|rgbd|envelope|overlay|reconstruction|identity"),
    ("grasp", r"grasp|finger|close|alignment"),
]


def area_of_method(name: str) -> str:
    if name in METHOD_OVERRIDES:
        return METHOD_OVERRIDES[name]
    for area, pattern in RULES:
        if re.search(pattern, name):
            return area
    return ""


def main():
    layout, units, unplaced = {}, {}, []
    for kind, table in (("skills", SKILLS), ("experiments", EXPERIMENTS)):
        for d in sorted((REPO / "shared" / kind).iterdir()):
            if d.is_dir():
                area = table.get(d.name)
                if not area:
                    unplaced.append(f"{kind}/{d.name}")
                    continue
                layout[f"shared/{kind}/{d.name}"] = f"api/{area}/{d.name}"
                units.setdefault(d.name, set()).add(area)
    for d in sorted((REPO / "methods").iterdir()):
        if d.is_dir():
            # a method named like a skill or an experiment is the same capability: one folder
            same = units.get(d.name) or units.get(d.name.replace("_", "-"))
            area = (sorted(same)[0] if same and d.name in units else None) or area_of_method(d.name)
            if not area:
                unplaced.append(f"methods/{d.name}")
                continue
            layout[f"methods/{d.name}"] = f"api/{area}/{d.name}"
            units.setdefault(d.name, set()).add(area)
    for d in sorted((REPO / "designs").iterdir()):
        if d.is_dir():
            layout[f"designs/{d.name}"] = f"api/parts/{d.name}"
    split = {n: sorted(a) for n, a in units.items() if len(a) > 1}
    OUT.write_text(json.dumps({"areas": AREAS, "layout": layout}, indent=1, ensure_ascii=False))
    import collections
    print("placed", len(layout), "unplaced", unplaced, "one name in two areas", split)
    print(collections.Counter(v.split("/")[1] for v in layout.values()))
    return layout


if __name__ == "__main__":
    main()
