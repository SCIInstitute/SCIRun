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


#ifndef CORE_ALGORITHMS_VISUALIZATION_VTKDATAALGORITHM_H
#define CORE_ALGORITHMS_VISUALIZATION_VTKDATAALGORITHM_H

#include <Core/Algorithms/Base/AlgorithmBase.h>
#include <Core/Algorithms/Visualization/share.h>

namespace SCIRun
{
  namespace Core
  {
    namespace Algorithms
    {
      namespace VtkVisualization
      {
        ALGORITHM_PARAMETER_DECL(DefaultColorR);
        ALGORITHM_PARAMETER_DECL(DefaultColorG);
        ALGORITHM_PARAMETER_DECL(DefaultColorB);
        ALGORITHM_PARAMETER_DECL(DefaultColorA);
        ALGORITHM_PARAMETER_DECL(NodeRadius);
        ALGORITHM_PARAMETER_DECL(NodeResolution);
        ALGORITHM_PARAMETER_DECL(EdgeRadius);
        ALGORITHM_PARAMETER_DECL(EdgeResolution);
        ALGORITHM_PARAMETER_DECL(UseNormals);
        ALGORITHM_PARAMETER_DECL(ShowNodes);
        ALGORITHM_PARAMETER_DECL(ShowEdges);
        ALGORITHM_PARAMETER_DECL(ShowFaces);
        ALGORITHM_PARAMETER_DECL(ShowAllFaces);
        ALGORITHM_PARAMETER_DECL(ShowVolume);
        ALGORITHM_PARAMETER_DECL(ShowDataValues);
        ALGORITHM_PARAMETER_DECL(ShowNodeIndices);
        ALGORITHM_PARAMETER_DECL(ShowEdgeIndices);
        ALGORITHM_PARAMETER_DECL(ShowFaceIndices);
        ALGORITHM_PARAMETER_DECL(ShowCellIndices);
        ALGORITHM_PARAMETER_DECL(ShowCoordinates);
        ALGORITHM_PARAMETER_DECL(NodesColoring);
        ALGORITHM_PARAMETER_DECL(EdgesColoring);
        ALGORITHM_PARAMETER_DECL(FacesColoring);
        ALGORITHM_PARAMETER_DECL(VolumeColoring);
        ALGORITHM_PARAMETER_DECL(TextColoring);
        ALGORITHM_PARAMETER_DECL(TextColor);
        ALGORITHM_PARAMETER_DECL(TextSize);
        ALGORITHM_PARAMETER_DECL(ModuleID);
      }

      namespace Visualization
      {
        class SCISHARE VtkDataAlgorithm : public AlgorithmBase
        {
         public:
          VtkDataAlgorithm();

          AlgorithmOutput run(const AlgorithmInput& input) const override;
        };
      }
    }
  }
}

#endif
