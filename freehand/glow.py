"""Pictures drawn by the graphics card: the glowing ribbons and the dark cloth behind the window."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Property, QSize, Signal
from PySide6.QtOpenGL import (QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLShader, QOpenGLShaderProgram,
                              QOpenGLVertexArrayObject)
from PySide6.QtGui import QOpenGLContext
from PySide6.QtQml import qmlRegisterType
from PySide6.QtQuick import QQuickFramebufferObject, QQuickOpenGLUtils

log = logging.getLogger("freehand")
SHADERS = Path(__file__).parent / "qml" / "shaders"
CORNERS = """#version 330 core
out vec2 at;
void main() {  // one triangle that covers everything
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    at = p;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}"""


class _Painter(QQuickFramebufferObject.Renderer):
    def __init__(self) -> None:
        super().__init__()
        self.program = self.vao = None
        self.shader, self.values = "", {}

    def createFramebufferObject(self, size: QSize) -> QOpenGLFramebufferObject:
        self.target = QOpenGLFramebufferObject(size, QOpenGLFramebufferObjectFormat())  # Qt deletes it; see render
        return self.target

    def synchronize(self, item: "Glow") -> None:
        self.shader = item._shader
        self.values = {"time": item._time, "energy": item._energy, "voice": item._voice, "warm": item._warm,
                       "aspect": item.width() / max(1.0, item.height())}

    def _prepare(self) -> None:
        self.program = QOpenGLShaderProgram()
        self.program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, CORNERS)
        self.program.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment,
                                             (SHADERS / f"{self.shader}.frag").read_text("utf-8"))
        if not self.program.link():
            log.error("effect %s: %s", self.shader, self.program.log())
        self.vao = QOpenGLVertexArrayObject()
        self.vao.create()

    def render(self) -> None:
        if self.program is None:
            self._prepare()
        gl = QOpenGLContext.currentContext().functions()
        size = self.framebufferObject().size()
        gl.glViewport(0, 0, size.width(), size.height())
        gl.glDisable(0x0BE2)  # blending
        gl.glDisable(0x0B71)  # depth test
        gl.glDisable(0x0C11)  # scissor test
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(0x4000)
        if self.program.isLinked():
            self.program.bind()
            for name, value in self.values.items():
                where = self.program.uniformLocation(name)
                if where >= 0:
                    self.program.setUniformValue1f(where, float(value))
            self.vao.bind()
            gl.glDrawArrays(0x0004, 0, 3)
            self.vao.release()
            self.program.release()
        QQuickOpenGLUtils.resetOpenGLState()  # leave nothing behind for the rest of the window


class Glow(QQuickFramebufferObject):
    """shader is "orb" or "silk". It is drawn again only when one of its numbers changes."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._shader, self._time, self._energy, self._voice, self._warm = "orb", 0.0, 0.0, 0.0, 0.0
        self.setMirrorVertically(True)

    def createRenderer(self) -> _Painter:
        self._painter = _Painter()  # kept here, or Python would throw it away
        return self._painter

    def _put(self, name: str, value) -> None:
        if getattr(self, name) != value:
            setattr(self, name, value)
            self.changed.emit()
            self.update()

    shader = Property(str, lambda s: s._shader, lambda s, v: s._put("_shader", v), notify=changed)
    time = Property(float, lambda s: s._time, lambda s, v: s._put("_time", v), notify=changed)
    energy = Property(float, lambda s: s._energy, lambda s, v: s._put("_energy", v), notify=changed)
    voice = Property(float, lambda s: s._voice, lambda s, v: s._put("_voice", v), notify=changed)
    warm = Property(float, lambda s: s._warm, lambda s, v: s._put("_warm", v), notify=changed)


def register() -> None:
    qmlRegisterType(Glow, "Freehand", 1, 0, "Glow")
