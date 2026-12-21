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

#include "VtkRenderer.h"
#include <Core/GeometryPrimitives/BBox.h>
#include <Graphics/Widgets/Widget.h>
#include <glm/gtc/quaternion.hpp>
#include <glm/gtx/matrix_decompose.hpp>
#include <iostream>
#include "VtkOrientationOverlay.h"
#include "VtkOverlay.h"
#include "VtkScaleBarOverlay.h"

using namespace SCIRun;
using namespace Render;
using namespace Core::Datatypes;
using namespace Core::Geometry;

#ifdef WITH_VTK

VtkRenderer::VtkRenderer()
{
  widgetUpdater_ = std::make_unique<VtkWidgetUpdateService>(this);
}

VtkRenderer::~VtkRenderer() {}

// Rendering-----------------------------------------------------------------------------------------
void VtkRenderer::renderFrame()
{
  if (!initialized_) return;

  renderWindow_->SetSize(width_, height_);

  renderer_->ResetCameraClippingRange();

  renderWindow_->Render();

  w2i_->Modified();
  w2i_->Update();

  vtkImageData* image = w2i_->GetOutput();

  int dims[3];
  image->GetDimensions(dims);

  int numComponents = image->GetNumberOfScalarComponents();

  imagePixels_ = static_cast<unsigned char*>(image->GetScalarPointer());

  if (numComponents == 3)
  {
    int bytesPerLine = dims[0] * 3;

    image_ = QImage(imagePixels_, dims[0], dims[1], bytesPerLine, QImage::Format_RGB888).copy();
  }
  else if (numComponents == 4)
  {
    int bytesPerLine = dims[0] * 4;

    image_ = QImage(imagePixels_, dims[0], dims[1], bytesPerLine, QImage::Format_RGBA8888).copy();
  }

// VTK is usually vertically flipped relative to Qt
#if QT_VERSION >= QT_VERSION_CHECK(6, 9, 0)
  image_ = image_.flipped(Qt::Vertical);
#else
  image_ = image_.mirrored(false, true);
#endif

  int* size = renderWindow_->GetSize();

  // std::cout << "VTK size " << size[0] << " x " << size[1] << std::endl;

  // std::cout << "Qt DPR " << devicePixelRatio_ << std::endl;
}

// Interaction---------------------------------------------------------------------------------------
void VtkRenderer::resize(uint32_t width, uint32_t height, double dpr)
{
  width_ = width;
  height_ = height;

  if (dpr != devicePixelRatio_)
  {
    devicePixelRatio_ = dpr;
    image_.setDevicePixelRatio(devicePixelRatio_);
  }

  if (!initialized_) return;

  if (renderWindow_)
  {
    renderWindow_->SetSize(width, height);
  }

  if (renderer_)
  {
    renderer_->SetViewport(0.0, 0.0, 1.0, 1.0);
  }

  if (overlayManager_)
  {
    overlayManager_->resize(static_cast<int>(width), static_cast<int>(height));
  }
}

void VtkRenderer::mousePress(float x, float y, MouseButton btn)
{
  cameraController_.mousePress(x, y, btn);
}

void VtkRenderer::mouseMove(float x, float y, [[maybe_unused]] MouseButton btn)
{
  cameraController_.mouseMove(x, y);

  renderFrame();
}

void VtkRenderer::mouseRelease()
{
  cameraController_.mouseRelease();
}

void VtkRenderer::mouseWheel(int32_t delta)
{
  cameraController_.mouseWheel(delta);

  renderFrame();
}

void VtkRenderer::autoView()
{
  if (!initialized_) return;

  renderer_->ResetCamera();

  renderFrame();
}

// Data----------------------------------------------------------------------------------------------
void VtkRenderer::updateGeometries(const std::vector<VtkGeometryObjectHandle>& geometries)
{
  if (!initialized_) initialize();

  renderer_->RemoveAllViewProps();
  actors_.clear();
  textActors_.clear();

  surfaceMappers_.clear();
  volumeMappers_.clear();

  actorWidgets_.clear();

  for (const auto& geo : geometries)
  {
    addGeometry(geo);
  }

  applyHighlight();
  applyShading();
  applyFog();

  if (first_update_)
  {
    renderer_->ResetCamera();
    first_update_ = false;
  }

  renderer_->ComputeVisiblePropBounds(bounds_);
  double diag = ComputeSceneDiag();
  cameraController_.setMinZoomDistance(static_cast<float>(diag * 0.01));
}

void VtkRenderer::updateClippingPlanes(const std::vector<Core::Datatypes::ClippingPlane>& planes)
{
  clippingPlanes_ = planes;

  rebuildClippingPlanes();

  applyClippingPlanesToScene();

  renderFrame();
}

void VtkRenderer::setOrientationAxesVisible(bool visible)
{
  if (overlayManager_)
  {
    overlayManager_->setVisible(OverlayType::Orientation, visible);
    renderFrame();
  }
}

void VtkRenderer::setOrientationAxesSize(int size)
{
  if (overlayManager_)
  {
    if (auto orientationOverlay = overlayManager_->overlay<VtkOrientationOverlay>())
    {
      orientationOverlay->setSize(size);
      renderFrame();
    }
  }
}

void VtkRenderer::setOrientationAxesPosX(int x)
{
  if (overlayManager_)
  {
    if (auto orientationOverlay = overlayManager_->overlay<VtkOrientationOverlay>())
    {
      orientationOverlay->setPosX(x);
      renderFrame();
    }
  }
}

void VtkRenderer::setOrientationAxesPosY(int y)
{
  if (overlayManager_)
  {
    if (auto orientationOverlay = overlayManager_->overlay<VtkOrientationOverlay>())
    {
      orientationOverlay->setPosY(y);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbVisible(bool visible)
{
  if (overlayManager_)
  {
    overlayManager_->setVisible(OverlayType::Scalebar, visible);
    renderFrame();
  }
}

void VtkRenderer::setSbFontSize(int size)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setFontSize(size);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbLength(double length)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setLength(length);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbHeight(double height)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setHeight(height);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbMultiplier(double mul)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setMultiplier(mul);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbNumTicks(double num)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setNumTicks(num);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbLineWidth(double width)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setLineWidth(width);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbLineColor(double color)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setLineColor(color);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbUnit(const std::string& unit)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setUnit(unit);
      renderFrame();
    }
  }
}

void VtkRenderer::setSbProjLength(double length)
{
  if (overlayManager_)
  {
    if (auto scaleBarOverlay = overlayManager_->overlay<VtkScaleBarOverlay>())
    {
      scaleBarOverlay->setProjLength(length);
      renderFrame();
    }
  }
}

void VtkRenderer::saveScreenshot(const QString& filename)
{
  if (image_.isNull()) return;
  image_.save(filename);
}

void VtkRenderer::setAmbientValue(double value)
{
  shading_.ambient = value;
  applyShading();
}

void VtkRenderer::setDiffuseValue(double value)
{
  shading_.diffuse = value;
  applyShading();
}

void VtkRenderer::setSpecularValue(double value)
{
  shading_.specular = value;
  applyShading();
}

void VtkRenderer::setShininessValue(double value)
{
  shading_.shininess = value;
  applyShading();
}

void VtkRenderer::setLightColor(int index, float r, float g, float b)
{
  if (index < 0 || index >= NUM_LIGHTS) return;

  auto& light = lights_[index];

  light.r = r;
  light.g = g;
  light.b = b;

  applyLighting();
}

void VtkRenderer::setLightInclination(int index, float inclination)
{
  if (index < 0 || index >= NUM_LIGHTS) return;

  lights_[index].inclination = inclination;

  applyLighting();
}

void VtkRenderer::setLightAzimuth(int index, float azimuth)
{
  if (index < 0 || index >= NUM_LIGHTS) return;

  lights_[index].azimuth = azimuth;

  applyLighting();
}

void VtkRenderer::setLightOn(int index, bool value)
{
  if (index < 0 || index >= NUM_LIGHTS) return;

  lights_[index].on = value;

  applyLighting();
}

void VtkRenderer::setFogIntensity(double value)
{
  fog_.intensity = std::clamp(value, 0.0, 1.0);
  applyFog();
}

void VtkRenderer::setFogStart(double value)
{
  fog_.start = value;
  applyFog();
}

void VtkRenderer::setFogEnd(double value)
{
  fog_.end = value;
  applyFog();
}

void VtkRenderer::setFogColor(float r, float g, float b)
{
  fog_.color[0] = std::clamp(r, 0.0f, 1.0f);
  fog_.color[1] = std::clamp(g, 0.0f, 1.0f);
  fog_.color[2] = std::clamp(b, 0.0f, 1.0f);
  applyFog();
}

glm::mat4 VtkRenderer::getWorldToProjection() const
{
  if (!renderer_) return glm::mat4(1.0f);

  auto camera = renderer_->GetActiveCamera();
  if (!camera) return glm::mat4(1.0f);

  double clipping[2];
  camera->GetClippingRange(clipping);

  auto result = camera->GetCompositeProjectionTransformMatrix(renderer_->GetTiledAspectRatio(),
      clipping[0],  // near
      clipping[1]   // far
  );

  glm::mat4 glmResult(1.0f);

  for (int r = 0; r < 4; ++r)
  {
    for (int c = 0; c < 4; ++c)
    {
      glmResult[c][r] = result->GetElement(r, c);
    }
  }

  return glmResult;
}

glm::vec3 VtkRenderer::computeWorldPosition(int x, int y, const glm::vec3& planePoint, const glm::vec3& planeNormal) const
{
  if (!renderer_) return planePoint;

  // Convert Qt-style top-left coordinates into VTK display coords.
  int* size = renderWindow_->GetSize();
  const double px = std::round(x * devicePixelRatio_);
  const double pyQt = std::round(y * devicePixelRatio_);
  const double py = size[1] - 1 - pyQt;

  // Near point
  renderer_->SetDisplayPoint(px, py, 0.0);

  renderer_->DisplayToWorld();

  double nearPt4[4];
  renderer_->GetWorldPoint(nearPt4);

  if (std::abs(nearPt4[3]) < 1e-12) return planePoint;

  glm::vec3 nearPt(static_cast<float>(nearPt4[0] / nearPt4[3]), static_cast<float>(nearPt4[1] / nearPt4[3]), static_cast<float>(nearPt4[2] / nearPt4[3]));

  // Far point
  renderer_->SetDisplayPoint(px, py, 1.0);

  renderer_->DisplayToWorld();

  double farPt4[4];
  renderer_->GetWorldPoint(farPt4);

  if (std::abs(farPt4[3]) < 1e-12) return planePoint;

  glm::vec3 farPt(static_cast<float>(farPt4[0] / farPt4[3]), static_cast<float>(farPt4[1] / farPt4[3]), static_cast<float>(farPt4[2] / farPt4[3]));

  glm::vec3 rayDir = glm::normalize(farPt - nearPt);

  const float denom = glm::dot(planeNormal, rayDir);

  if (std::abs(denom) < 1e-6f) return planePoint;

  const float t = glm::dot(planePoint - nearPt, planeNormal) / denom;

  return nearPt + t * rayDir;
}

void VtkRenderer::doInitialWidgetUpdate([[maybe_unused]] Graphics::Datatypes::WidgetHandle widget, [[maybe_unused]] int x, [[maybe_unused]] int y) {}

void VtkRenderer::removeAllGeomObjects() {}

void VtkRenderer::setWidgetInteractionMode([[maybe_unused]] MouseButton button) {}

Graphics::Datatypes::WidgetHandle VtkRenderer::select(int x, int y, [[maybe_unused]] const Graphics::Datatypes::WidgetList& widgets)
{
  if (!initialized_) return nullptr;

  vtkNew<vtkCellPicker> picker;

  picker->PickFromListOn();

  for (auto& pair : actorWidgets_)
  {
    picker->AddPickList(pair.first);
  }

  const int px = static_cast<int>(std::round(x * devicePixelRatio_));
  const int pyQt = static_cast<int>(std::round(y * devicePixelRatio_));
  const int py = renderWindow_->GetSize()[1] - 1 - pyQt;

  if (!picker->Pick(px, py, 0, renderer_)) return nullptr;

  auto actor = picker->GetActor();
  if (!actor) return nullptr;

  auto it = actorWidgets_.find(actor);
  if (it == actorWidgets_.end()) return nullptr;

  activeWidgetGroup_ = actorWidgetGroups_[actor];
  lastPicker_ = picker;

  return it->second;
}

void VtkRenderer::setHighlightedWidget(Graphics::Datatypes::WidgetHandle widget)
{
  highlightedWidget_ = widget;
}

void VtkRenderer::clearHighlight()
{
  highlightedWidget_.reset();
}

void VtkRenderer::applyHighlight()
{
  if (!highlightedWidget_) return;

  for (const auto& [prop, widget] : actorWidgets_)
  {
    if (widget != highlightedWidget_) continue;

    auto actor = vtkActor::SafeDownCast(prop);
    if (!actor) continue;

    actor->GetProperty()->SetColor(1.0, 0.0, 0.0);
  }
}

VtkInteractionContext VtkRenderer::getInteractionContext() const
{
  VtkInteractionContext ctx;

  ctx.worldToProjection = getWorldToProjection();

  ctx.projectionToWorld = glm::inverse(ctx.worldToProjection);

  auto camera = renderer_->GetActiveCamera();

  double pos[3];
  camera->GetPosition(pos);

  ctx.cameraPosition = {static_cast<float>(pos[0]), static_cast<float>(pos[1]), static_cast<float>(pos[2])};

  double focal[3];
  camera->GetFocalPoint(focal);

  ctx.focalPoint = {static_cast<float>(focal[0]), static_cast<float>(focal[1]), static_cast<float>(focal[2])};

  double up[3];
  camera->GetViewUp(up);

  ctx.viewUp = {static_cast<float>(up[0]), static_cast<float>(up[1]), static_cast<float>(up[2])};

  int* size = renderWindow_->GetSize();

  ctx.viewportWidth = size[0];
  ctx.viewportHeight = size[1];

  return ctx;
}

void VtkRenderer::beginWidgetInteraction(Graphics::Datatypes::WidgetHandle widget, MouseButton button, int x, int y)
{
  if (!widgetUpdater_) return;

  widgetUpdater_->setCurrentWidget(widget);
  widgetUpdater_->setButtonPushed(button);

  widgetUpdater_->beginInteraction(x, y, lastPicker_);
}

void VtkRenderer::widgetMouseMove(int x, int y)
{
  if (!widgetUpdater_) return;

  widgetUpdater_->updateWidget(x, y);

  auto transform = widgetUpdater_->widgetTransform();

  applyWidgetPreviewTransform(transform);

  renderFrame();
}

void VtkRenderer::endWidgetInteraction()
{
  if (widgetUpdater_) widgetUpdater_->reset();

  for (auto& [prop, widget] : actorWidgets_)
  {
    auto actor = vtkActor::SafeDownCast(prop);
    if (!actor) continue;
    actor->SetUserTransform(nullptr);
  }
}

bool VtkRenderer::widgetMoved() const
{
  glm::mat4 t = widgetUpdater_->widgetTransform();

  return glm::length(glm::vec4(t[3])) > 1e-6f;
}

glm::mat4 VtkRenderer::getWidgetTransform() const
{
  if (!widgetUpdater_) return glm::mat4(1.0f);

  return widgetUpdater_->widgetTransform();
}

vtkSmartPointer<vtkMatrix4x4> glmToVtk(const glm::mat4& m)
{
  auto vtkMat = vtkSmartPointer<vtkMatrix4x4>::New();

  for (int r = 0; r < 4; ++r)
  {
    for (int c = 0; c < 4; ++c)
    {
      vtkMat->SetElement(r, c, m[c][r]);
    }
  }

  return vtkMat;
}

void VtkRenderer::applyWidgetPreviewTransform(const glm::mat4& mat)
{
  auto vtkMat = glmToVtk(mat);

  for (auto& [prop, widget] : actorWidgets_)
  {
    auto actor = vtkActor::SafeDownCast(prop);
    if (!actor) continue;

    auto groupIt = actorWidgetGroups_.find(prop);

    if (groupIt == actorWidgetGroups_.end()) continue;

    if (groupIt->second != activeWidgetGroup_) continue;

    actor->SetUserMatrix(vtkMat);
  }
}

// void VtkRenderer::applyWidgetPreviewTransform(const glm::mat4& mat)
//{
//   glm::vec3 scale;
//   glm::quat rotation;
//   glm::vec3 translation;
//   glm::vec3 skew;
//   glm::vec4 perspective;
//
//   glm::decompose(mat, scale, rotation, translation, skew, perspective);
//   float uniformScale = 1.0f;
//   //std::max({scale.x, scale.y, scale.z});
//
//   glm::mat4 handleMat =
//       glm::translate(glm::mat4(1.f), translation) *
//       glm::mat4_cast(rotation) *
//       glm::scale(glm::mat4(1.f), glm::vec3(uniformScale));
//
//   auto vtkMat = glmToVtk(mat);
//   auto vtkHandleMat = glmToVtk(handleMat);
//
//   for (auto& [prop, widget] : actorWidgets_)
//   {
//     auto actor = vtkActor::SafeDownCast(prop);
//     if (!actor) continue;
//
//     auto groupIt = actorWidgetGroups_.find(prop);
//
//     if (groupIt == actorWidgetGroups_.end()) continue;
//
//     if (groupIt->second != activeWidgetGroup_) continue;
//
//     auto id = widget->uniqueID();
//     if (id.find("Edge") != std::string::npos)
//     {
//       actor->SetUserMatrix(vtkMat);
//     }
//     else
//     {
//       actor->SetUserMatrix(vtkHandleMat);
//     }
//   }
// }

void VtkRenderer::rebuildClippingPlanes()
{
  if (!initialized_) return;

  vtkClippingPlanes_.clear();

  double sceneDiag = ComputeSceneDiag();

  for (const auto& clip : clippingPlanes_)
  {
    if (!clip.visible) continue;

    auto plane = vtkSmartPointer<vtkPlane>::New();

    double nx = clip.x;
    double ny = clip.y;
    double nz = clip.z;

    double len = std::sqrt(nx * nx + ny * ny + nz * nz);

    if (len < 1e-10)
    {
      nx = 1.0;
      ny = 0.0;
      nz = 0.0;
    }
    else
    {
      nx /= len;
      ny /= len;
      nz /= len;
    }

    if (clip.reverseNormal)
    {
      nx = -nx;
      ny = -ny;
      nz = -nz;
    }

    double worldD = clip.d * 0.5 * sceneDiag;

    plane->SetNormal(nx, ny, nz);

    auto [cx, cy, cz] = ComputeSceneCenter();
    plane->SetOrigin(cx + nx * worldD, cy + ny * worldD, cz + nz * worldD);

    vtkClippingPlanes_.push_back(plane);
  }
}

void VtkRenderer::applyClippingPlanesToScene()
{
  for (auto& mapper : surfaceMappers_)
  {
    mapper->RemoveAllClippingPlanes();

    for (auto& plane : vtkClippingPlanes_)
      mapper->AddClippingPlane(plane);
  }

  for (auto& mapper : volumeMappers_)
  {
    mapper->RemoveAllClippingPlanes();

    for (auto& plane : vtkClippingPlanes_)
      mapper->AddClippingPlane(plane);
  }

  if (textAsActors_)
    applyClippingPlanesToTextActors();
  else
    applyClippingPlanesToTextHierarchy();
}

void VtkRenderer::applyClippingPlanesToTextActors()
{
  for (auto& actor : textActors_)
  {
    if (!actor) continue;

    double p[3];
    actor->GetPosition(p);

    bool visible = true;

    for (auto& plane : vtkClippingPlanes_)
    {
      if (plane && plane->EvaluateFunction(p) < 0.0)
      {
        visible = false;
        break;
      }
    }

    actor->SetVisibility(visible ? 1 : 0);
  }
}

void VtkRenderer::applyClippingPlanesToTextHierarchy()
{
  textHierarchies_.points->Reset();
  textHierarchies_.labels->Reset();

  for (const auto& label : textHierarchies_.sourceLabels)
  {
    double p[3] = {label.position.x(), label.position.y(), label.position.z()};

    bool visible = true;

    for (auto& plane : vtkClippingPlanes_)
    {
      if (plane->EvaluateFunction(p) < 0.0)
      {
        visible = false;
        break;
      }
    }

    if (visible)
    {
      textHierarchies_.points->InsertNextPoint(label.position.x(), label.position.y(), label.position.z());

      textHierarchies_.labels->InsertNextValue(label.text);
    }
  }

  textHierarchies_.points->Modified();
  textHierarchies_.labels->Modified();
  textHierarchies_.polyData->Modified();
}

void VtkRenderer::setBackgroundColor(const QColor& color)
{
  if (!initialized_) return;
  bgColor_ = color;
  renderer_->SetBackground(bgColor_.redF(), bgColor_.greenF(), bgColor_.blueF());
}

void VtkRenderer::initialize()
{
  renderWindow_ = vtkSmartPointer<vtkRenderWindow>::New();
  renderWindow_->SetOffScreenRendering(1);

  renderer_ = vtkSmartPointer<vtkRenderer>::New();

  renderWindow_->AddRenderer(renderer_);

  renderer_->SetBackground(bgColor_.redF(), bgColor_.greenF(), bgColor_.blueF());

  w2i_ = vtkSmartPointer<vtkWindowToImageFilter>::New();
  w2i_->SetInput(renderWindow_);

  // overlay
  overlayManager_ = std::make_unique<VtkOverlayManager>();
  // orientation axes
  auto orientationOverlay = std::make_unique<VtkOrientationOverlay>();
  orientationOverlay->setVisible(true);
  overlayManager_->addOverlay(OverlayType::Orientation, std::move(orientationOverlay));
  // scale bar
  auto scalebarOverlay = std::make_unique<VtkScaleBarOverlay>();
  scalebarOverlay->setVisible(false);
  overlayManager_->addOverlay(OverlayType::Scalebar, std::move(scalebarOverlay));
  //
  overlayManager_->resize(static_cast<int>(width_), static_cast<int>(height_));
  overlayManager_->initialize(renderer_);

  // camera
  vtkCamera* camera = renderer_->GetActiveCamera();
  cameraController_.setCamera(camera);

  cameraObserver_ = vtkSmartPointer<vtkCallbackCommand>::New();

  cameraObserver_->SetClientData(this);

  cameraObserver_->SetCallback([](vtkObject*, unsigned long, void* clientData, void*) {
    auto self = static_cast<VtkRenderer*>(clientData);

    self->onCameraModified();
  });

  camera->AddObserver(vtkCommand::ModifiedEvent, cameraObserver_);

  overlayManager_->cameraChanged(camera);

  //lighting
  renderer_->AutomaticLightCreationOff();
  renderer_->RemoveAllLights();
  lights_[0].on = true;
  applyLighting();

  initialized_ = true;
}

void VtkRenderer::onCameraModified()
{
  if (!initialized_) return;

  vtkCamera* camera = renderer_->GetActiveCamera();

  overlayManager_->cameraChanged(camera);
}

namespace {
bool geometryIsText(const VtkGeometryObjectHandle& geo)
{
  return geo->type == GeometryType::TEXT_LABELS || geo->type == GeometryType::NODE_LABELS || geo->type == GeometryType::EDGE_LABELS || geo->type == GeometryType::FACE_LABELS ||
         geo->type == GeometryType::CELL_LABELS;
}
}

void VtkRenderer::addGeometry(const VtkGeometryObjectHandle& geo)
{
  if (!geo) return;

  // text only
  if (geometryIsText(geo))
  {
    renderTextLabels(geo);
    return;
  }

  auto poly = vtkPolyData::SafeDownCast(geo->dataObject);

  if (poly)
  {
    switch (geo->type)
    {
    case GeometryType::SPHERE: renderSpheres(poly, geo); return;

    case GeometryType::CYLINDER:
    case GeometryType::EDGE: renderCylinders(poly, geo); return;

    case GeometryType::STREAMLINE: renderStreamlines(poly, geo); return;

    default: break;
    }
  }

  if (!geo->dataObject) return;

  if (auto image = vtkImageData::SafeDownCast(geo->dataObject))
  {
    renderImageData(image, geo);
    return;
  }

  if (auto grid = vtkUnstructuredGrid::SafeDownCast(geo->dataObject))
  {
    renderUnstructuredGrid(grid, geo);
    return;
  }

  if (poly)
  {
    renderPolyData(poly, geo);
    return;
  }

  std::cout << "Unsupported VTK dataset" << std::endl;
}

void VtkRenderer::renderPolyData(vtkPolyData* poly, const VtkGeometryObjectHandle& geo)
{
  if (!initialized_) return;

  if (!poly) return;

  double range[2];
  poly->GetScalarRange(range);

  auto mapper = vtkSmartPointer<vtkPolyDataMapper>::New();

  mapper->SetInputData(poly);

  auto actor = vtkSmartPointer<vtkActor>::New();

  if (geo->tfn.fromColorMap)
  {
    mapper->ScalarVisibilityOn();
    mapper->SetColorModeToMapScalars();
    mapper->SetScalarModeToUsePointData();
    mapper->SetScalarRange(range);

    auto lut = createLookupTable(geo->tfn, range);

    mapper->SetLookupTable(lut);
  }
  else
  {
    mapper->ScalarVisibilityOff();

    applyColor(actor, geo->material);
  }

  surfaceMappers_.push_back(mapper);

  applyCurrentClippingPlanes(mapper.Get());

  actor->SetMapper(mapper);

  renderer_->AddActor(actor);

  actors_.push_back(actor);

  if (geo->widget)
  {
    actorWidgets_[actor] = geo->widget;
    actorWidgetGroups_[actor] = geo->widgetGroupId;
  }
}

void VtkRenderer::renderUnstructuredGrid(vtkUnstructuredGrid* ugrid, const VtkGeometryObjectHandle& geo)
{
  if (!initialized_) return;

  if (!ugrid) return;

  double range[2];
  ugrid->GetScalarRange(range);

  auto mapper = vtkSmartPointer<vtkDataSetMapper>::New();

  mapper->SetInputData(ugrid);

  surfaceMappers_.push_back(mapper);

  applyCurrentClippingPlanes(mapper.Get());

  auto actor = vtkSmartPointer<vtkActor>::New();

  if (geo->tfn.fromColorMap)
  {
    mapper->ScalarVisibilityOn();
    mapper->SetColorModeToMapScalars();
    mapper->SetScalarModeToUsePointData();
    mapper->SetScalarRange(range);

    auto lut = createLookupTable(geo->tfn, range);

    mapper->SetLookupTable(lut);
  }
  else
  {
    mapper->ScalarVisibilityOff();

    applyColor(actor, geo->material);
  }

  actor->SetMapper(mapper);

  renderer_->AddActor(actor);

  actors_.push_back(actor);
}

void VtkRenderer::renderImageData(vtkImageData* image, const VtkGeometryObjectHandle& geo)
{
  if (!initialized_) return;

  auto mapper = vtkSmartPointer<vtkSmartVolumeMapper>::New();
  mapper->SetInputData(image);

  volumeMappers_.push_back(mapper);

  applyCurrentClippingPlanes(mapper.Get());

  auto volumeProperty = vtkSmartPointer<vtkVolumeProperty>::New();
  volumeProperty->ShadeOff();
  volumeProperty->SetInterpolationTypeToLinear();

  //----------------------------------
  // Opacity transfer function
  //----------------------------------

  auto opacity = vtkSmartPointer<vtkPiecewiseFunction>::New();

  //----------------------------------
  // Color transfer function
  //----------------------------------

  auto color = vtkSmartPointer<vtkColorTransferFunction>::New();

  if (geo->tfn.fromColorMap)
  {
    double minVal = geo->tfn.range[0];
    double maxVal = geo->tfn.range[1];

    const auto& colors = geo->tfn.colors;
    const auto& opacities = geo->tfn.opacities;

    const size_t n = std::min(colors.size() / 3, opacities.size());

    if (n == 1)
    {
      color->AddRGBPoint(minVal, colors[0], colors[1], colors[2]);

      color->AddRGBPoint(maxVal, colors[0], colors[1], colors[2]);

      opacity->AddPoint(minVal, opacities[0]);
      opacity->AddPoint(maxVal, opacities[0]);
    }
    else
    {
      for (size_t i = 0; i < n; ++i)
      {
        double t = static_cast<double>(i) / (n - 1);
        double scalar = minVal + t * (maxVal - minVal);

        color->AddRGBPoint(scalar, colors[3 * i], colors[3 * i + 1], colors[3 * i + 2]);

        opacity->AddPoint(scalar, opacities[i]);
      }
    }
  }
  else
  {
    double range[2];
    image->GetScalarRange(range);

    color->AddRGBPoint(range[0], geo->tfn.colors[0], geo->tfn.colors[1], geo->tfn.colors[2]);

    color->AddRGBPoint(range[1], geo->tfn.colors[0], geo->tfn.colors[1], geo->tfn.colors[2]);

    opacity->AddPoint(range[0], 0.0);
    opacity->AddPoint(range[1], geo->tfn.opacities[0]);
  }

  volumeProperty->SetScalarOpacity(opacity);
  volumeProperty->SetColor(color);

  auto volume = vtkSmartPointer<vtkVolume>::New();
  volume->SetMapper(mapper);
  volume->SetProperty(volumeProperty);

  renderer_->AddVolume(volume);
}

void VtkRenderer::renderCylinders(vtkPolyData* poly, const VtkGeometryObjectHandle& geo)
{
  if (!initialized_) return;

  if (!poly) return;

  auto tube = vtkSmartPointer<vtkTubeFilter>::New();
  tube->SetInputData(poly);
  tube->SetRadius(geo->radius);
  tube->SetNumberOfSides(geo->resolution);
  tube->CappingOn();
  tube->Update();

  double range[2];
  poly->GetScalarRange(range);

  auto mapper = vtkSmartPointer<vtkPolyDataMapper>::New();
  mapper->SetInputConnection(tube->GetOutputPort());
  auto actor = vtkSmartPointer<vtkActor>::New();

  if (geo->tfn.fromColorMap)
  {
    mapper->ScalarVisibilityOn();
    mapper->SetScalarRange(range);
    mapper->SetLookupTable(createLookupTable(geo->tfn, range));
  }
  else
  {
    mapper->ScalarVisibilityOff();
    applyColor(actor, geo->material);
  }

  surfaceMappers_.push_back(mapper);

  applyCurrentClippingPlanes(mapper.Get());

  actor->SetMapper(mapper);

  renderer_->AddActor(actor);
  actors_.push_back(actor);

  if (geo->widget)
  {
    actorWidgets_[actor] = geo->widget;
    actorWidgetGroups_[actor] = geo->widgetGroupId;
  }
}

void VtkRenderer::renderStreamlines(vtkPolyData* poly, const VtkGeometryObjectHandle& geo)
{
  if (!initialized_) return;

  if (!poly) return;

  auto tube = vtkSmartPointer<vtkTubeFilter>::New();
  tube->SetInputData(poly);
  tube->SetRadius(geo->radius);
  tube->SetNumberOfSides(geo->resolution);
  tube->CappingOff();
  tube->Update();

  double range[2];
  poly->GetScalarRange(range);

  auto mapper = vtkSmartPointer<vtkPolyDataMapper>::New();
  mapper->SetInputConnection(tube->GetOutputPort());
  auto actor = vtkSmartPointer<vtkActor>::New();

  if (geo->tfn.fromColorMap)
  {
    mapper->ScalarVisibilityOn();
    mapper->SetScalarRange(range);
    mapper->SetLookupTable(createLookupTable(geo->tfn, range));
  }
  else
  {
    mapper->ScalarVisibilityOff();
    applyColor(actor, geo->material);
  }

  surfaceMappers_.push_back(mapper);

  applyCurrentClippingPlanes(mapper.Get());

  actor->SetMapper(mapper);

  renderer_->AddActor(actor);
  actors_.push_back(actor);
}

void VtkRenderer::renderSpheres(vtkPolyData* poly, const VtkGeometryObjectHandle& geo)
{
  if (!initialized_) return;

  if (!poly) return;

  auto sphere = vtkSmartPointer<vtkSphereSource>::New();
  sphere->SetRadius(geo->radius);
  sphere->SetThetaResolution(geo->resolution);
  sphere->SetPhiResolution(geo->resolution);

  double range[2];
  poly->GetScalarRange(range);

  auto mapper = vtkSmartPointer<vtkGlyph3DMapper>::New();
  mapper->SetInputData(poly);
  mapper->SetSourceConnection(sphere->GetOutputPort());
  auto actor = vtkSmartPointer<vtkActor>::New();

  if (geo->tfn.fromColorMap)
  {
    mapper->ScalarVisibilityOn();
    mapper->SetScalarRange(range);
    mapper->SetLookupTable(createLookupTable(geo->tfn, range));
  }
  else
  {
    mapper->ScalarVisibilityOff();
    applyColor(actor, geo->material);
  }

  surfaceMappers_.push_back(mapper);

  applyCurrentClippingPlanes(mapper.Get());

  actor->SetMapper(mapper);

  renderer_->AddActor(actor);
  actors_.push_back(actor);

  if (geo->widget)
  {
    actorWidgets_[actor] = geo->widget;
    actorWidgetGroups_[actor] = geo->widgetGroupId;
  }
}

namespace {

void sampleColorMap(const VtkGeometryObject::TransferFunc& tfn, double scalar, double& r, double& g, double& b)
{
  const auto numColors = tfn.colors.size() / 3;

  if (numColors == 0)
  {
    r = g = b = 1.0;
    return;
  }

  if (numColors == 1)
  {
    r = tfn.colors[0];
    g = tfn.colors[1];
    b = tfn.colors[2];
    return;
  }

  const double minValue = tfn.range[0];
  const double maxValue = tfn.range[1];

  double t = 0.0;

  if (maxValue > minValue)
  {
    t = (scalar - minValue) / (maxValue - minValue);
  }

  t = std::clamp(t, 0.0, 1.0);

  const double pos = t * (numColors - 1);

  const int i0 = static_cast<int>(std::floor(pos));
  const int i1 = std::min(i0 + 1, static_cast<int>(numColors - 1));

  const double frac = pos - i0;

  const int c0 = i0 * 3;
  const int c1 = i1 * 3;

  r = tfn.colors[c0] * (1.0 - frac) + tfn.colors[c1] * frac;
  g = tfn.colors[c0 + 1] * (1.0 - frac) + tfn.colors[c1 + 1] * frac;
  b = tfn.colors[c0 + 2] * (1.0 - frac) + tfn.colors[c1 + 2] * frac;
}

}

void VtkRenderer::renderTextLabels(const VtkGeometryObjectHandle& geo)
{
  if (geo->tfn.fromColorMap)
  {
    renderTextAsActors(geo);
    textAsActors_ = true;
  }
  else
  {
    renderTextAsHierarchy(geo);
    textAsActors_ = false;
  }
}

void VtkRenderer::renderTextAsActors(const Core::Datatypes::VtkGeometryObjectHandle& geo)
{
  for (const auto& label : geo->textLabels)
  {
    // evaluate against clipping planes
    double p[3] = {label.position.x(), label.position.y(), label.position.z()};
    bool visible = true;

    for (auto& plane : vtkClippingPlanes_)
    {
      if (plane->EvaluateFunction(p) < 0.0)
      {
        visible = false;
        break;
      }
    }

    if (!visible) continue;

    auto actor = vtkSmartPointer<vtkBillboardTextActor3D>::New();

    actor->SetInput(label.text.c_str());

    actor->SetPosition(label.position.x(), label.position.y(), label.position.z());

    auto prop = actor->GetTextProperty();

    prop->SetFontSize(static_cast<int>(geo->textStyle.size));

    double scalar = label.scalar;

    double r, g, b;
    sampleColorMap(geo->tfn, scalar, r, g, b);

    prop->SetColor(r, g, b);

    renderer_->AddActor(actor);
    textActors_.push_back(actor);
  }
}

void VtkRenderer::renderTextAsHierarchy(const Core::Datatypes::VtkGeometryObjectHandle& geo)
{
  auto points = vtkSmartPointer<vtkPoints>::New();

  auto labels = vtkSmartPointer<vtkStringArray>::New();
  labels->SetName("labels");

  for (const auto& label : geo->textLabels)
  {
    // evaluate against clipping planes
    double p[3] = {label.position.x(), label.position.y(), label.position.z()};
    bool visible = true;

    for (auto& plane : vtkClippingPlanes_)
    {
      if (plane->EvaluateFunction(p) < 0.0)
      {
        visible = false;
        break;
      }
    }

    if (visible)
    {
      points->InsertNextPoint(label.position.x(), label.position.y(), label.position.z());
      labels->InsertNextValue(label.text);
    }
  }

  auto polyData = vtkSmartPointer<vtkPolyData>::New();
  polyData->SetPoints(points);
  polyData->GetPointData()->AddArray(labels);

  textHierarchies_ = {points, labels, polyData, geo->textLabels};

  auto hierarchy = vtkSmartPointer<vtkPointSetToLabelHierarchy>::New();

  hierarchy->SetInputData(polyData);
  hierarchy->SetLabelArrayName("labels");

  auto textProp = vtkSmartPointer<vtkTextProperty>::New();

  textProp->SetFontSize(static_cast<int>(geo->textStyle.size));

  textProp->SetColor(geo->textStyle.color[0], geo->textStyle.color[1], geo->textStyle.color[2]);

  hierarchy->SetTextProperty(textProp);

  auto mapper = vtkSmartPointer<vtkLabelPlacementMapper>::New();

  mapper->SetInputConnection(hierarchy->GetOutputPort());

  auto actor = vtkSmartPointer<vtkActor2D>::New();

  actor->SetMapper(mapper);

  renderer_->AddActor(actor);
}

void VtkRenderer::applyColor(vtkActor* actor, const VtkGeometryObject::Material& mat)
{
  if (!actor) return;

  auto prop = actor->GetProperty();

  prop->SetColor(mat.color[0], mat.color[1], mat.color[2]);

  prop->SetOpacity(mat.opacity);
}

void VtkRenderer::applyShading()
{
  for (auto& actor : actors_)
  {
    if (!actor) continue;

    auto prop = actor->GetProperty();

    prop->SetAmbient(shading_.ambient);
    prop->SetDiffuse(shading_.diffuse);
    prop->SetSpecular(shading_.specular);
    prop->SetSpecularPower(shading_.shininess);
  }
  renderFrame();
}

void VtkRenderer::applyLighting()
{
  if (!renderer_) return;

  for (int i = 0; i < NUM_LIGHTS; ++i)
  {
    const auto& state = lights_[i];
    auto& light = vtkLights_[i];

    if (!light)
    {
      light = vtkSmartPointer<vtkLight>::New();
      light->SetLightTypeToCameraLight();

      renderer_->AddLight(light);
    }

    light->SetSwitch(state.on ? 1 : 0);
    light->SetColor(state.r, state.g, state.b);

    const double ci = std::cos(state.inclination);
    const double si = std::sin(state.inclination);
    const double ca = std::cos(state.azimuth);
    const double sa = std::sin(state.azimuth);

    const double x = ci * sa;
    const double y = si;
    const double z = ci * ca;

    // Camera-relative directional light.
    light->SetPositional(false);
    light->SetPosition(x, y, z);
    light->SetFocalPoint(0.0, 0.0, 0.0);
  }

  renderFrame();
}

void VtkRenderer::applyFogToActor(vtkActor* actor)
{
  if (!actor) return;

  auto* shader = actor->GetShaderProperty();
  if (!shader) return;

  shader->ClearAllFragmentShaderReplacements();

  double diag = ComputeSceneDiag();
  double dist = ComputeSceneCenterToEyeDistance() - diag / 2.0;
  const double start = dist + fog_.start * diag;
  const double end = dist + std::max(fog_.end, fog_.start + 1e-6) * diag;
  const double intensity = fog_.intensity;

  std::ostringstream fogCode;

  fogCode << "//VTK::Light::Impl\n"
          << "  float fogDistance = length(vertexVCVSOutput.xyz);\n"
          << "  float fogFactor = clamp((fogDistance - " << start << ") / " << (end - start) << ", 0.0, 1.0);\n"
          << "  fogFactor *= " << intensity << ";\n"
          << "  vec3 fogColor = vec3(" << fog_.color[0] << ", " << fog_.color[1] << ", " << fog_.color[2] << ");\n"
          << "  gl_FragData[0].rgb = mix("
             "gl_FragData[0].rgb, fogColor, fogFactor);\n";

  shader->AddFragmentShaderReplacement("//VTK::Light::Impl", true, fogCode.str(), false);
}

void VtkRenderer::applyFog()
{
  if (fog_.intensity <= 0.0)
  {
    clearFog();
    return;
  }

  if (!renderer_) return;

  auto actors = renderer_->GetActors();
  actors->InitTraversal();

  while (auto* actor = actors->GetNextActor())
  {
    applyFogToActor(actor);
  }

  renderFrame();
}

void VtkRenderer::clearFog()
{
  if (!renderer_) return;

  auto actors = renderer_->GetActors();
  actors->InitTraversal();

  while (auto* actor = actors->GetNextActor())
  {
    auto* shader = actor->GetShaderProperty();
    if (!shader) return;

    shader->ClearAllFragmentShaderReplacements();
  }

  renderFrame();
}

vtkSmartPointer<vtkLookupTable> VtkRenderer::createLookupTable(const VtkGeometryObject::TransferFunc& tfn, double range[2])
  {
  auto lut = vtkSmartPointer<vtkLookupTable>::New();

  if (tfn.colors.empty())
  {
    lut->SetRange(range);
    lut->SetHueRange(0.667, 0.0);
    lut->Build();
    return lut;
  }

  const size_t n = std::min(tfn.colors.size() / 3, tfn.opacities.empty() ? tfn.colors.size() / 3 : tfn.opacities.size());

  lut->SetNumberOfTableValues(static_cast<vtkIdType>(n));
  lut->SetRange(range);

  for (size_t i = 0; i < n; ++i)
  {
    double a = 1.0;

    if (i < tfn.opacities.size()) a = tfn.opacities[i];

    lut->SetTableValue(static_cast<vtkIdType>(i), tfn.colors[3 * i], tfn.colors[3 * i + 1], tfn.colors[3 * i + 2], a);
  }

  lut->Build();

  return lut;
}

double VtkRenderer::ComputeSceneDiag()
{
  double sx = bounds_[1] - bounds_[0];
  double sy = bounds_[3] - bounds_[2];
  double sz = bounds_[5] - bounds_[4];

  return std::sqrt(sx * sx + sy * sy + sz * sz);
}

double VtkRenderer::ComputeSceneCenterToEyeDistance()
{
  auto camera = renderer_->GetActiveCamera();

  double pos[3];
  camera->GetPosition(pos);

  double focal[3];
  camera->GetFocalPoint(focal);

  double dx = focal[0] - pos[0];
  double dy = focal[1] - pos[1];
  double dz = focal[2] - pos[2];

  return std::sqrt(dx * dx + dy * dy + dz * dz);
}

std::array<double, 3> VtkRenderer::ComputeSceneCenter()
{
  double cx = 0.5 * (bounds_[0] + bounds_[1]);
  double cy = 0.5 * (bounds_[2] + bounds_[3]);
  double cz = 0.5 * (bounds_[4] + bounds_[5]);

  return {cx, cy, cz};
}

#endif
