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


#include <Interface/Modules/Visualization/ShowFieldVtkDialog.h>
#include <Modules/Visualization/ShowFieldVtk.h>
#include <Core/Algorithms/Visualization/VtkDataAlgorithm.h>
#include <Dataflow/Network/ModuleStateInterface.h>
#include <Core/Algorithms/Base/AlgorithmVariableNames.h>
#include <Core/GeometryPrimitives/Point.h>

using namespace SCIRun::Gui;
using namespace SCIRun::Dataflow::Networks;
using namespace SCIRun::Core::Datatypes;
using namespace SCIRun::Core::Geometry;
using namespace SCIRun::Modules::Visualization;
using namespace SCIRun::Core::Algorithms;
using namespace SCIRun::Core::Algorithms::VtkVisualization::Parameters;

ShowFieldVtkDialog::ShowFieldVtkDialog(const std::string& name, ModuleStateHandle state,
  QWidget* parent /* = 0 */)
  : ModuleDialogGeneric(state, parent)
{
  setupUi(this);
  setWindowTitle(QString::fromStdString(name));
  fixSize();

  addDoubleSpinBoxManager(defaultColorRDoubleSpinBox_, DefaultColorR);
  addDoubleSpinBoxManager(defaultColorGDoubleSpinBox_, DefaultColorG);
  addDoubleSpinBoxManager(defaultColorBDoubleSpinBox_, DefaultColorB);
  addDoubleSpinBoxManager(defaultColorADoubleSpinBox_, DefaultColorA);
  addDoubleSpinBoxManager(scaleSphereDoubleSpinBox_, NodeRadius);
  addSpinBoxManager(sphereResolutionSpinBox, NodeResolution);
  addDoubleSpinBoxManager(scaleEdgeDoubleSpinBox_, EdgeRadius);
  addSpinBoxManager(cylinder_res_spin, EdgeResolution);
  addCheckBoxManager(useFaceNormalsCheckBox_, UseNormals);
  addCheckBoxManager(showNodesCheckBox_, ShowNodes);
  addCheckBoxManager(showFacesCheckBox_, ShowFaces);
  addCheckBoxManager(showAllFacesCheckBox_, ShowAllFaces);
  addCheckBoxManager(showEdgesCheckBox_, ShowEdges);
  addCheckBoxManager(showVolumeCheckBox_, ShowVolume);
  addCheckBoxManager(showDataValuesCheckBox_, ShowDataValues);
  addCheckBoxManager(showNodeIndicesCheckBox_, ShowNodeIndices);
  addCheckBoxManager(showEdgeIndicesCheckBox_, ShowEdgeIndices);
  addCheckBoxManager(showFaceIndicesCheckBox_, ShowFaceIndices);
  addCheckBoxManager(showCellIndicesCheckBox_, ShowCellIndices);
  addCheckBoxManager(renderIndicesLocationsCheckBox_, ShowCoordinates);
  addRadioButtonGroupManager({defaultNodeColoringButton_, colormapLookupNodeColoringButton_}, NodesColoring);
  addRadioButtonGroupManager({ defaultEdgeColoringButton_, colormapLookupEdgeColoringButton_ }, EdgesColoring);
  addRadioButtonGroupManager({ defaultFaceColoringButton_, colormapLookupFaceColoringButton_ }, FacesColoring);
  addRadioButtonGroupManager({ defaultVolumeColoringButton_, colormapLookupVolumeColoringButton_ }, VolumeColoring);
  addRadioButtonGroupManager({ textColoringRadioButton_, colormapLookupTextRadioButton_ }, TextColoring);
  addSpinBoxManager(textSizeSpinBox_, TextSize);

  connect(textColorPushButton_, &QPushButton::clicked, this, &ShowFieldVtkDialog::assignDefaultTextColor);
  connect(showDataValuesCheckBox_, &QCheckBox::toggled, textColoringRadioButton_, &QWidget::setEnabled);
  connect(showDataValuesCheckBox_, &QCheckBox::toggled, colormapLookupTextRadioButton_, &QWidget::setEnabled);
}

void ShowFieldVtkDialog::pullSpecial()
{
  //defaultMeshColor_ = colorFromState(Parameters::DefaultMeshColor);
  defaultTextColor_ = colorFromState(TextColor);

  QString styleSheet =
      "QLabel{ background: rgb(" + QString::number(defaultTextColor_.red()) + "," + QString::number(defaultTextColor_.green()) + "," + QString::number(defaultTextColor_.blue()) + "); }";
  textColorLabel_->setStyleSheet(styleSheet);

  textColoringRadioButton_->setEnabled(state_->getValue(ShowDataValues).toBool());
  colormapLookupTextRadioButton_->setEnabled(state_->getValue(ShowDataValues).toBool());
  //nodesTab_->setEnabled(state_->getValue(Parameters::NodesAvailable).toBool());
  //displayOptionsTabs_->setTabText(0, nodesTab_->isEnabled() ? "Nodes" : "NO NODES");
  //edgesTab_->setEnabled(state_->getValue(Parameters::EdgesAvailable).toBool());
  //displayOptionsTabs_->setTabText(1, edgesTab_->isEnabled() ? "Edges" : "NO EDGES");
  //facesTab_->setEnabled(state_->getValue(Parameters::FacesAvailable).toBool());
  //displayOptionsTabs_->setTabText(2, facesTab_->isEnabled() ? "Faces" : "NO FACES");
}

void ShowFieldVtkDialog::push()
{
  if (!pulling_)
  {
    pushColor();
  }
}

void ShowFieldVtkDialog::pushColor()
{
  colorToState(TextColor, defaultTextColor_);
  //colorToState(Parameters::DefaultMeshColor, defaultMeshColor_);

  QString styleSheet =
      "QLabel{ background: rgb(" + QString::number(defaultTextColor_.red()) + "," + QString::number(defaultTextColor_.green()) + "," + QString::number(defaultTextColor_.blue()) + "); }";
  textColorLabel_->setStyleSheet(styleSheet);
}

void ShowFieldVtkDialog::assignDefaultTextColor()
{
  auto newColor = QColorDialog::getColor(defaultTextColor_, this, "Choose default text color");
  if (newColor.isValid())
  {
    defaultTextColor_ = newColor;
    // TODO: set color of button to this color
    // defaultMeshColorButton_->set
    pushColor();
  }
}
