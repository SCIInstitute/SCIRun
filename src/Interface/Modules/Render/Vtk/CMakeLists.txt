SET(QT_USE_QTOPENGL TRUE)
SET(LIBS ${LIBS} ${QT_GRAPHICS_LIBRARIES} ${QT_LIBRARIES})

FIND_PACKAGE(OpenGL REQUIRED)
INCLUDE_DIRECTORIES(${OPENGL_INCLUDE_DIRS})
SET(LIBS ${LIBS} ${OPENGL_LIBRARIES} ${TBB_LIBRARY_MALLOC} ${TBB_LIBRARY})

SET(SRCS ${SRCS}
  VtkCameraController.cc
  VtkOrientationOverlay.cc
  VtkOverlayManager.cc
  VtkQWidget.cc
  VtkRenderer.cc
  VtkScaleBarOverlay.cc
  VtkRendererCollaborators.cc
)

SET(MOC_HEADERS
  VtkCameraController.h
  VtkOrientationOverlay.h
  VtkOverlay.h
  VtkOverlayManager.h
  VtkQWidget.h
  VtkRenderer.h
  VtkScaleBarOverlay.h
  VtkRendererCollaborators.h
  share.h
)

QT_WRAP_CPP(MOC_OUTFILES "${MOC_HEADERS}")

SCIRUN_ADD_LIBRARY(Interface_Modules_Render_Vtk
  ${SRCS}
  ${MOC_HEADERS}
  ${MOC_OUTFILES}
)

TARGET_LINK_LIBRARIES(Interface_Modules_Render_Vtk
  Interface_Modules_Base
  Core_Algorithms_Visualization
  Core_Datatypes
  Modules_Render
  Graphics_Widgets
  ${LIBS}
  VTK::CommonCore
  VTK::FiltersSources
  VTK::FiltersCore
  VTK::RenderingCore
  VTK::RenderingOpenGL2
  VTK::RenderingAnnotation
  VTK::RenderingVolumeOpenGL2
  VTK::InteractionStyle
  VTK::RenderingLabel
  ${SCI_SPIRE_LIBRARY}
)

vtk_module_autoinit(
TARGETS Interface_Modules_Render_Vtk
MODULES
    VTK::RenderingOpenGL2
    VTK::RenderingVolumeOpenGL2
    VTK::InteractionStyle
    VTK::RenderingLabel
)

IF(BUILD_SHARED_LIBS)
  ADD_DEFINITIONS(-DBUILD_Interface_Modules_Render_Vtk)
ENDIF(BUILD_SHARED_LIBS)
