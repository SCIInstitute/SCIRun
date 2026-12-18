/*
   For more information, please see: http://software.sci.utah.edu

   The MIT License

   Copyright (c) 2020 Scientific Computing and Imaging Institute,
   University of Utah.

   Permission is hereby granted, free of charge, to any person obtaining a
   copy of this software and associated documentation files (the "Software"),
   to deal in the Software without restriction, including without limitation
   the rights to use, copy, modify, merge, publish, distribute, sublicense,
   and/or sell copies of the Software, and to permit persons to whom the
   Software is furnished to do so, subject to the following conditions:

   The above copyright notice and this permission notice shall be included
   in all copies or substantial portions of the Software.

   THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
   OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
   FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
   THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
   LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
   FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
   DEALINGS IN THE SOFTWARE.
*/

#pragma once

#include <vector>
#include <cstdio>


#ifdef WITH_VTK
#include <Core/Datatypes/VTK/VtkIncludes.h>
#include "VtkCameraController.h"
#include "VtkOverlayManager.h"

#include <Core/Datatypes/Feedback.h>
#include <Core/Datatypes/VTK/VtkGeometry.h>
#include <Interface/Modules/Render/Vtk/share.h>
#include <Interface/Modules/Render/Vtk/VtkRendererCollaborators.h>

#include <glm/glm.hpp>
#include <QImage>
#include <QColor>

#include <unordered_map>

namespace SCIRun {
namespace Graphics {
  namespace Datatypes {

    class WidgetBase;
    using WidgetHandle = SharedPointer<WidgetBase>;
    using WidgetList = std::vector<WidgetHandle>;
    using WidgetListIterator = WidgetList::const_iterator;

  }
}
}

namespace SCIRun {
namespace Render {

class SCISHARE VtkRenderer
{
public:
  VtkRenderer();
  virtual ~VtkRenderer();

  //Rendering---------------------------------------------------------------------------------------
  void renderFrame(); //renders frame with current OpenGL context

  //Interaction-------------------------------------------------------------------------------------
  void resize(uint32_t width, uint32_t height, double dpr = 1.0);
  void mousePress(float x, float y, MouseButton btn);
  void mouseMove(float x, float y, MouseButton btn);
  void mouseRelease();
  void mouseWheel(int32_t delta);
  void autoView();

  //Data--------------------------------------------------------------------------------------------
  void updateGeometries(const std::vector<Core::Datatypes::VtkGeometryObjectHandle>& geometries);
  //clipping planes
  void updateClippingPlanes(const std::vector<Core::Datatypes::ClippingPlane>& planes);
  //bg
  void setBackgroundColor(const QColor& color);
  QColor getBackgroundColor() const { return bgColor_; }
  //orientation axes
  void setOrientationAxesVisible(bool visible);
  void setOrientationAxesSize(int size);
  void setOrientationAxesPosX(int x);
  void setOrientationAxesPosY(int y);
  //scale bar
  void setSbVisible(bool visible);
  void setSbFontSize(int size);
  void setSbLength(double length);
  void setSbHeight(double height);
  void setSbMultiplier(double mul);
  void setSbNumTicks(double num);
  void setSbLineWidth(double width);
  void setSbLineColor(double color);
  void setSbUnit(const std::string& unit);
  void setSbProjLength(double length);
  //screenshot
  void saveScreenshot(const QString& filename);
  //shading
  void setAmbientValue(double value);
  void setDiffuseValue(double value);
  void setSpecularValue(double value);
  void setShininessValue(double value);
  //----------------------------------------
  // Lighting
  //----------------------------------------
  void setLightColor(int index, float r, float g, float b);
  void setLightInclination(int index, float inclination);
  void setLightOn(int index, bool value);
  void setLightAzimuth(int index, float azimuth);
  //fog
  void setFogIntensity(double value);
  void setFogStart(double value);
  void setFogEnd(double value);
  void setFogColor(float r, float g, float b);

  //Getters-----------------------------------------------------------------------------------------
  uint32_t width() {return width_;}
  uint32_t height() {return height_;}
  const unsigned char* imagePixels() const { return imagePixels_; }
  QImage image() const { return image_; }
  glm::mat4 getWorldToProjection() const;
  glm::vec3 computeWorldPosition(int x, int y,
      const glm::vec3& planePoint,
      const glm::vec3& planeNormal) const;


  //widgets
  void doInitialWidgetUpdate(Graphics::Datatypes::WidgetHandle widget, int x, int y);
  void removeAllGeomObjects();
  void setWidgetInteractionMode(MouseButton button);
  Graphics::Datatypes::WidgetHandle select(int x, int y, const Graphics::Datatypes::WidgetList& widgets);
  void setHighlightedWidget(Graphics::Datatypes::WidgetHandle widget);
  void clearHighlight();
  void applyHighlight();
  VtkInteractionContext getInteractionContext() const;
  void beginWidgetInteraction(Graphics::Datatypes::WidgetHandle widget, MouseButton button, int x, int y);
  void widgetMouseMove(int x, int y);
  void endWidgetInteraction();
  bool widgetMoved() const;
  glm::mat4 getWidgetTransform() const;
  void applyWidgetPreviewTransform(const glm::mat4& mat);

 private:
  static int vtkRendererInstances;

  uint32_t width_  {16};
  uint32_t height_ {16};
  double devicePixelRatio_{1.0};
  uint32_t framesAccumulated {0};

  bool isScivis {true};

  void initialize();

  void onCameraModified();

    //----------------------------------------
  // Geometry dispatch
  //----------------------------------------
  void addGeometry(const Core::Datatypes::VtkGeometryObjectHandle& geo);

  //----------------------------------------
  // Dataset renderers
  //----------------------------------------
  void renderPolyData(vtkPolyData* poly, const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderUnstructuredGrid(vtkUnstructuredGrid* grid, const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderImageData(vtkImageData* image, const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderSpheres(vtkPolyData* poly, const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderCylinders(vtkPolyData* poly, const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderStreamlines(vtkPolyData* poly, const Core::Datatypes::VtkGeometryObjectHandle& geo);
  // Text renderer
  void renderTextLabels(const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderTextAsActors(const Core::Datatypes::VtkGeometryObjectHandle& geo);
  void renderTextAsHierarchy(const Core::Datatypes::VtkGeometryObjectHandle& geo);

  //----------------------------------------
  // Materials / transfer functions
  //----------------------------------------
  void applyColor(vtkActor* actor, const Core::Datatypes::VtkGeometryObject::Material& mat);
  vtkSmartPointer<vtkLookupTable> createLookupTable(const Core::Datatypes::VtkGeometryObject::TransferFunc& tfn, double range[2]);
  void applyShading();

  //----------------------------------------
  // Lighting
  //----------------------------------------
  void applyLighting();

  //fog
  void applyFogToActor(vtkActor* actor);
  void applyFog();
  void clearFog();

  //clipping planes
  void rebuildClippingPlanes();
  void applyClippingPlanesToScene();
  void applyClippingPlanesToTextActors();
  void applyClippingPlanesToTextHierarchy();

  template <class MapperT>
  void applyCurrentClippingPlanes(MapperT* mapper)
  {
    if (!mapper) return;

    for (const auto& plane : vtkClippingPlanes_)
    {
      mapper->AddClippingPlane(plane);
    }
  }

  double ComputeSceneDiag();
  double ComputeSceneCenterToEyeDistance();
  std::array<double, 3> ComputeSceneCenter();

  bool initialized_ = false;
  bool first_update_ = true;
  vtkSmartPointer<vtkRenderer> renderer_;
  vtkSmartPointer<vtkRenderWindow> renderWindow_;
  std::vector<vtkSmartPointer<vtkActor>> actors_;
  vtkSmartPointer<vtkWindowToImageFilter> w2i_;
  bool textAsActors_{true};
  std::vector<vtkSmartPointer<vtkBillboardTextActor3D>> textActors_;
  struct TextHierarchyInfo
  {
    vtkSmartPointer<vtkPoints> points;
    vtkSmartPointer<vtkStringArray> labels;
    vtkSmartPointer<vtkPolyData> polyData;

    std::vector<Core::Datatypes::VtkGeometryObject::TextLabel> sourceLabels;
  };
  TextHierarchyInfo textHierarchies_;
  double bounds_[6];

  VtkCameraController cameraController_;

  //mappers
  std::vector<vtkSmartPointer<vtkMapper>> surfaceMappers_;
  std::vector<vtkSmartPointer<vtkAbstractMapper3D>> volumeMappers_;

  std::vector<Core::Datatypes::ClippingPlane> clippingPlanes_;
  std::vector<vtkSmartPointer<vtkPlane>> vtkClippingPlanes_;

  //bgcolor
  QColor bgColor_{QColor::fromRgbF(0.1, 0.2, 0.4)};

  //shading
  Core::Datatypes::VtkGeometryObject::Shading shading_{0.0f, 1.0f, 0.0f, 1.0f};

  //lights
  struct LightState
  {
    bool on = false;
    float r = 1.0f;
    float g = 1.0f;
    float b = 1.0f;
    float inclination = 0.0f;  // Radians
    float azimuth = 0.0f;      // Radians
  };
  static constexpr int NUM_LIGHTS = 4;
  std::array<LightState, NUM_LIGHTS> lights_;
  std::array<vtkSmartPointer<vtkLight>, NUM_LIGHTS> vtkLights_;

  //fog
  struct FogSettings
  {
    double intensity = 0.0;
    double start = 0.0;
    double end = 100.0;
    float color[3] = {0.5f, 0.5f, 0.5f};
  };
  FogSettings fog_;

  //layers
  vtkSmartPointer<vtkCallbackCommand> cameraObserver_;
  std::unique_ptr<VtkOverlayManager> overlayManager_;

  unsigned char* imagePixels_ = nullptr;
  QImage image_;

  //widgets
  std::unordered_map<vtkProp*, Graphics::Datatypes::WidgetHandle> actorWidgets_;
  std::unordered_map<vtkProp*, std::string> actorWidgetGroups_;
  Graphics::Datatypes::WidgetHandle highlightedWidget_;
  std::unique_ptr<VtkWidgetUpdateService> widgetUpdater_;
  vtkSmartPointer<vtkCellPicker> lastPicker_;
  std::string activeWidgetGroup_;
};

}}

#endif
