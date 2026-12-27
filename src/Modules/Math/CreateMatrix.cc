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


/// @todo Documentation Modules/Math/CreateMatrix.cc

#include <algorithm>
#include <map>

#include <Core/Algorithms/Base/AlgorithmPreconditions.h>
#include <Modules/Math/CreateMatrix.h>
#include <Core/Datatypes/MatrixIO.h>

using namespace SCIRun::Modules::Math;
using namespace SCIRun::Core::Datatypes;
using namespace SCIRun::Dataflow::Networks;

MODULE_INFO_DEF(CreateMatrix, Math, SCIRun)

ALGORITHM_PARAMETER_DEF(Math, TextEntry);
ALGORITHM_PARAMETER_DEF(Math, MatrixTextDelimiter);

namespace
{
  // Same extraction rules as the matrix stream parser, so both agree on where a row note starts.
  bool isNumeric(const std::string& field)
  {
    std::istringstream reader(field);
    double value;
    while (!(reader >> std::ws).eof())
    {
      if (!(reader >> value))
      {
        FloatNaNHelper<double> nan(value);
        if (!(reader >> nan))
          return false;
      }
    }
    return true;
  }

  // The parser collapses blank fields, which would silently shift later values left.
  // Returns an error message for the first blank field, or an empty string.
  std::string findBlankField(const std::string& text, char delimiter)
  {
    const auto isBlank = [](const std::string& s) { return s.find_first_not_of(" \t\r") == std::string::npos; };

    std::istringstream lines(text);
    std::string line;
    for (int lineNumber = 1; std::getline(lines, line); ++lineNumber)
    {
      if (isBlank(line) && line.find(delimiter) == std::string::npos)
        continue;

      line += delimiter; // so getline also yields a blank last field
      std::istringstream fields(line);
      std::string field;
      for (int fieldNumber = 1; std::getline(fields, field, delimiter); ++fieldNumber)
      {
        if (isBlank(field))
          return "Matrix parsing failed: line " + std::to_string(lineNumber) + ", field "
            + std::to_string(fieldNumber) + " is blank. Every field needs a number.";
        if (!isNumeric(field))
          break; // the rest of the line is a row note
      }
    }
    return {};
  }
}

CreateMatrix::CreateMatrix() : Module(staticInfo_)
{
  INITIALIZE_PORT(EnteredMatrix);
}

void CreateMatrix::setStateDefaults()
{
  auto state = get_state();
  state->setValue(Core::Algorithms::Math::Parameters::TextEntry, std::string());
  state->setValue(Core::Algorithms::Math::Parameters::MatrixTextDelimiter, std::string("Space"));
}

void CreateMatrix::execute()
{
  if (needToExecute())
  {
    auto state = get_state();
    auto matrixString = state->getValue(Core::Algorithms::Math::Parameters::TextEntry).toString();

    // The stream parser splits values on whitespace, so a non-space
    // delimiter is normalized to spaces first. Unknown or empty delimiter
    // names (e.g. networks saved before this option existed) fall through
    // to the historical space-delimited behavior.
    static const std::map<std::string, char> delimiters =
      {{"Space", ' '}, {"Comma", ','}, {"Semicolon", ';'}, {"Tab", '\t'}};
    const auto delimiterName = state->getValue(Core::Algorithms::Math::Parameters::MatrixTextDelimiter).toString();
    const auto delimiter = delimiters.find(delimiterName);
    if (delimiter != delimiters.end() && delimiter->second != ' ')
    {
      const auto blankFieldError = findBlankField(matrixString, delimiter->second);
      if (!blankFieldError.empty())
        THROW_ALGORITHM_INPUT_ERROR(blankFieldError);
      std::replace(matrixString.begin(), matrixString.end(), delimiter->second, ' ');
    }

    auto matrix(makeShared<DenseMatrix>());
    try
    {
      if (!matrixString.empty())
      {
        matrixString += "\n";
        std::istringstream reader(matrixString);

        reader >> *matrix;
      }
    }
    catch (...)
    {
      THROW_ALGORITHM_INPUT_ERROR("Matrix parsing failed.");
    }
    sendOutput(EnteredMatrix, matrix);
  }
}
