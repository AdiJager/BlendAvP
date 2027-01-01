"""Level validation package.

Rules live in checks/; orchestrator.py owns the registry and public API, and
operator.py is only the Blender UI adapter.
"""
from .operator import RIF_OT_validate_level
from .orchestrator import (
    collect_layout_issues,
    run_validate_level,
    validate_scene,
)
from .validator_functions_library import ValidationContext, ValidationReport
from .checks.audio import (
    _fragment_sound_problems,
    _sound_layout_problems,
    _track_sound_problems,
)
from .checks.doors import (
    _door_layout_problems,
)
from .checks.generators import (
    _budget_layout_problems,
)
from .checks.logic import (
    _mission_objective_problems,
    _virtual_switch_problems,
)
from .checks.messages import (
    _film_number_problems,
    _fmv_case_problems,
    _fmv_screen_problems,
    _message_trigger_problems,
    _scene_materials,
)
from .checks.modules import (
    _ai_cluster_problems,
    _module_layout_problems,
    _visibility_link_problems,
)
from .checks.navigation import (
    _path_layout_problems,
    _waypoint_layout_problems,
)
from .checks.objects import (
    _integrity_problems,
    _negative_scale_problems,
    _origin_problems,
    _texture_anim_problems,
    _uv_problems,
)
from .checks.simple_objects import (
    _alt_location_problems,
    _duplicate_location_problems,
    _fan_problems,
    _track_destruct_problems,
)

__all__ = [
    "RIF_OT_validate_level",
    "ValidationContext",
    "ValidationReport",
    "collect_layout_issues",
    "run_validate_level",
    "validate_scene",
    "_ai_cluster_problems",
    "_alt_location_problems",
    "_budget_layout_problems",
    "_door_layout_problems",
    "_duplicate_location_problems",
    "_fan_problems",
    "_film_number_problems",
    "_fmv_case_problems",
    "_fmv_screen_problems",
    "_fragment_sound_problems",
    "_integrity_problems",
    "_message_trigger_problems",
    "_mission_objective_problems",
    "_module_layout_problems",
    "_negative_scale_problems",
    "_origin_problems",
    "_path_layout_problems",
    "_scene_materials",
    "_sound_layout_problems",
    "_texture_anim_problems",
    "_track_destruct_problems",
    "_track_sound_problems",
    "_uv_problems",
    "_virtual_switch_problems",
    "_visibility_link_problems",
    "_waypoint_layout_problems",
]
