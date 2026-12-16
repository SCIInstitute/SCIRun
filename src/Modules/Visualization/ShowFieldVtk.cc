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


#include <Modules/Visualization/ShowFieldVtk.h>
#include <Core/Algorithms/Visualization/VtkDataAlgorithm.h>
#include <Core/Datatypes/Legacy/Field/FieldInformation.h>
#include <Core/Datatypes/VTK/VtkGeometry.h>
#include <Core/Datatypes/ColorMap.h>
#include <Core/Datatypes/Legacy/Field/Field.h>
#include <Core/Datatypes/Feedback.h>
#include <Core/Algorithms/Base/AlgorithmVariableNames.h>

#ifdef BUILD_Modules_Visualization
#pragma message("BUILD_Modules_Visualization defined")
#else
#pragma message("BUILD_Modules_Visualization NOT defined")
#endif

using namespace SCIRun;
using namespace Modules;
using namespace Modules::Visualization;
using namespace Core;
using namespace Datatypes;
using namespace Thread;
using namespace Dataflow::Networks;
using namespace Algorithms;
using namespace Core::Algorithms;
using namespace Core::Geometry;
using namespace VtkVisualization;
using namespace Datatypes;

MODULE_INFO_DEF(ShowFieldVtk, Visualization, SCIRun)

void ShowFieldVtk::setStateDefaults()
{
  setStateDoubleFromAlgo(Parameters::DefaultColorR);
  setStateDoubleFromAlgo(Parameters::DefaultColorG);
  setStateDoubleFromAlgo(Parameters::DefaultColorB);
  setStateDoubleFromAlgo(Parameters::DefaultColorA);
  setStateDoubleFromAlgo(Parameters::NodeRadius);
  setStateIntFromAlgo(Parameters::NodeResolution);
  setStateDoubleFromAlgo(Parameters::EdgeRadius);
  setStateIntFromAlgo(Parameters::EdgeResolution);
  setStateBoolFromAlgo(Parameters::UseNormals);
  setStateBoolFromAlgo(Parameters::ShowNodes);
  setStateBoolFromAlgo(Parameters::ShowFaces);
  setStateBoolFromAlgo(Parameters::ShowAllFaces);
  setStateBoolFromAlgo(Parameters::ShowEdges);
  setStateBoolFromAlgo(Parameters::ShowVolume);
  setStateBoolFromAlgo(Parameters::ShowDataValues);
  setStateBoolFromAlgo(Parameters::ShowNodeIndices);
  setStateBoolFromAlgo(Parameters::ShowEdgeIndices);
  setStateBoolFromAlgo(Parameters::ShowFaceIndices);
  setStateBoolFromAlgo(Parameters::ShowCellIndices);
  setStateBoolFromAlgo(Parameters::ShowCoordinates);
  setStateIntFromAlgo(Parameters::ModuleID);
  setStateIntFromAlgo(Parameters::NodesColoring);
  setStateIntFromAlgo(Parameters::EdgesColoring);
  setStateIntFromAlgo(Parameters::FacesColoring);
  setStateIntFromAlgo(Parameters::VolumeColoring);
  setStateIntFromAlgo(Parameters::TextColoring);
  setStateStringFromAlgo(Parameters::TextColor);
  setStateIntFromAlgo(Parameters::TextSize);
}

ShowFieldVtk::ShowFieldVtk() : Module(staticInfo_)
{
  INITIALIZE_PORT(Field);
  INITIALIZE_PORT(ColorMapObject);
  INITIALIZE_PORT(SceneGraph);

  static uint32_t lastMoudleID = 0;
  id = ++lastMoudleID;
}

void ShowFieldVtk::execute()
{
  auto field = getRequiredInput(Field);
  auto colorMap = getOptionalInput(ColorMapObject);



  if (needToExecute())
  {
    setAlgoDoubleFromState(Parameters::DefaultColorR);
    setAlgoDoubleFromState(Parameters::DefaultColorG);
    setAlgoDoubleFromState(Parameters::DefaultColorB);
    setAlgoDoubleFromState(Parameters::DefaultColorA);
    setAlgoDoubleFromState(Parameters::NodeRadius);
    setAlgoIntFromState(Parameters::NodeResolution);
    setAlgoDoubleFromState(Parameters::EdgeRadius);
    setAlgoIntFromState(Parameters::EdgeResolution);
    setAlgoBoolFromState(Parameters::UseNormals);
    setAlgoBoolFromState(Parameters::ShowNodes);
    setAlgoBoolFromState(Parameters::ShowFaces);
    setAlgoBoolFromState(Parameters::ShowAllFaces);
    setAlgoBoolFromState(Parameters::ShowEdges);
    setAlgoBoolFromState(Parameters::ShowVolume);
    setAlgoBoolFromState(Parameters::ShowDataValues);
    setAlgoBoolFromState(Parameters::ShowNodeIndices);
    setAlgoBoolFromState(Parameters::ShowEdgeIndices);
    setAlgoBoolFromState(Parameters::ShowFaceIndices);
    setAlgoBoolFromState(Parameters::ShowCellIndices);
    setAlgoBoolFromState(Parameters::ShowCoordinates);
    setAlgoIntFromState(Parameters::NodesColoring);
    setAlgoIntFromState(Parameters::EdgesColoring);
    setAlgoIntFromState(Parameters::FacesColoring);
    setAlgoIntFromState(Parameters::VolumeColoring);
    setAlgoIntFromState(Parameters::TextColoring);
    setAlgoStringFromState(Parameters::TextColor);
    setAlgoIntFromState(Parameters::TextSize);

    // this is mostly for user feedback for now.
    auto state = get_state();
    FieldInformation info(field);
    if (info.is_curvemesh())
    {
      state->setValue(Parameters::ShowEdges, true);
    }
    else if (info.is_pointcloudmesh())
    {
      state->setValue(Parameters::ShowEdges, false);
    }

    state->setValue(Parameters::ModuleID, static_cast<int>(id));
    setAlgoIntFromState(Parameters::ModuleID);

    auto output = algo().run(withInputData((Field, field)(ColorMapObject, optionalAlgoInput(colorMap))));
    sendOutputFromAlgorithm(SceneGraph, output);
  }
}

void ShowFieldVtk::processMeshComponentSelection(const ModuleFeedback& var)
{
  try
  {
    auto sel = dynamic_cast<const MeshComponentSelectionFeedback&>(var);
    if (sel.moduleId == Module::id().id_)
    {
      get_state()->setValue(Name("Show" + sel.component), sel.selected);
      enqueueExecuteAgain(false);
    }
  }
  catch (std::bad_cast&)
  {
    // ignore
  }
}
