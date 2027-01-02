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

#include <gtest/gtest.h>

#include <Core/Datatypes/Legacy/Field/FieldInformation.h>
#include <Core/Datatypes/Legacy/Field/FieldRNG.h>
#include <Core/Datatypes/Legacy/Field/VMesh.h>

using namespace SCIRun;
using namespace SCIRun::Core::Geometry;

TEST(StructHexVolMeshTest, RandomPointsAreUniformInCell)
{
  FieldInformation fi("StructHexVolMesh", 1, "double");
  auto mesh = CreateMesh(fi, 2, 2, 2);
  auto vmesh = mesh->vmesh();
  for (int n = 0; n < 8; ++n)
    vmesh->set_point(Point(n & 1, (n >> 1) & 1, n >> 2), VMesh::Node::index_type(n));

  FieldRNG rng(1);
  const int samples = 60000;
  int cornerX = 0, cornerY = 0, cornerZ = 0, cornerXYZ = 0;
  for (int i = 0; i < samples; ++i)
  {
    Point p;
    vmesh->get_random_point(p, VMesh::Elem::index_type(0), rng);
    if (p.x() > p.y() + p.z()) ++cornerX;
    if (p.y() > p.x() + p.z()) ++cornerY;
    if (p.z() > p.x() + p.y()) ++cornerZ;
    if (p.x() + p.y() + p.z() > 2) ++cornerXYZ;
  }

  // Each of these corners is a tetrahedron with 1/6 of the volume of the cube.
  EXPECT_NEAR(samples / 6, cornerX, 500);
  EXPECT_NEAR(samples / 6, cornerY, 500);
  EXPECT_NEAR(samples / 6, cornerZ, 500);
  EXPECT_NEAR(samples / 6, cornerXYZ, 500);
}
