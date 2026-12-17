"""Run an optional check synchronously or in cancellable GUI time slices."""
import time

import bpy

from . import blender_adapter as adapter, workflow


class InspectionJob:
    _iterator = None
    _timer = None

    def _begin(self, context):
        self._scene = context.scene
        self._key = workflow.scene_key(self._scene)
        s = self._scene.underwhere
        if self._key in workflow.BUSY:
            raise adapter.InputError("Wait for the analysis to finish, or cancel it.")
        self._iterator = self.steps(context)
        self._token = time.monotonic_ns()
        workflow.MODAL_OWNERS[self._key] = self._token
        workflow.JOB_LABELS[self._key] = self.bl_label
        workflow.BUSY.add(self._key)
        self._previous = s.status, s.progress, s.cancel_requested
        s.cancel_requested = False
        s.progress = 0.0

    def _advance(self, context, deadline):
        s = self._scene.underwhere
        while deadline is None or time.perf_counter() < deadline:
            try:
                s.progress = next(self._iterator)
            except StopIteration as done:
                self.complete(context, done.value)
                s.status, s.progress = "READY", 1.0
                self.cleanup()
                return {'FINISHED'}
        if context.area:
            context.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            self._begin(context)
            return self._advance(context, None)
        except Exception as exc:
            self.cleanup()
            return self.fail(context, exc)

    def invoke(self, context, event):
        if bpy.app.background:
            return self.execute(context)
        from .ui import JOBS
        try:
            self._begin(context)
            self._wm = context.window_manager
            self._timer = self._wm.event_timer_add(.03, window=context.window)
            self._wm.modal_handler_add(self)
            JOBS.append(self)
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self.cleanup()
            return self.fail(context, exc)

    def cleanup(self):
        from .ui import JOBS
        try:
            if self._iterator is not None:
                self._iterator.close()
        finally:
            self._iterator = None
            if self._timer:
                try:
                    self._wm.event_timer_remove(self._timer)
                except (ReferenceError, RuntimeError):
                    pass
                self._timer = None
            if hasattr(self, "_token") and workflow.MODAL_OWNERS.get(self._key) == self._token:
                workflow.MODAL_OWNERS.pop(self._key, None)
                workflow.JOB_LABELS.pop(self._key, None)
                workflow.BUSY.discard(self._key)
            if self in JOBS:
                JOBS.remove(self)

    def cancel(self, context):
        self.cleanup()
        try:
            s = self._scene.underwhere
            s.status, s.progress, s.cancel_requested = self._previous
        except (AttributeError, ReferenceError):
            pass

    def modal(self, context, event):
        if self._iterator is None:
            return {'CANCELLED'}
        try:
            if context.scene != self._scene:
                self.cancel(context)
                return {'CANCELLED'}
            s = self._scene.underwhere
            if s.cancel_requested or event.type == 'ESC':
                self.cancel(context)
                return {'CANCELLED'}
            if event.type != 'TIMER':
                return {'PASS_THROUGH'}
            return self._advance(context, time.perf_counter() + .025)
        except Exception as exc:
            self.cleanup()
            return self.fail(context, exc)
