"""Thin Blender UI adapter for the Validate Level command."""
import bpy

from .orchestrator import run_validate_level


class RIF_OT_validate_level(bpy.types.Operator):
    """Check the scene is fit to export, and say what to fix if it is not."""

    bl_idname = "object.rif_validate_level"
    bl_label = "Validate Level"
    bl_options = {"REGISTER"}

    def execute(self, context):
        """Run the validator via the package API."""
        return run_validate_level(self, context)
