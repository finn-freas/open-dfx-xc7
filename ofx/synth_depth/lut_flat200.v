(* abc9_lut=1 *)
module LUT1(output O, input I0);
  parameter [1:0] INIT = 0;
  specify
    (I0 => O) = 200;
  endspecify
endmodule
(* abc9_lut=2 *)
module LUT2(output O, input I0, input I1);
  parameter [3:0] INIT = 0;
  specify
    (I0 => O) = 200;
    (I1 => O) = 200;
  endspecify
endmodule
(* abc9_lut=3 *)
module LUT3(output O, input I0, input I1, input I2);
  parameter [7:0] INIT = 0;
  specify
    (I0 => O) = 200;
    (I1 => O) = 200;
    (I2 => O) = 200;
  endspecify
endmodule
(* abc9_lut=3 *)
module LUT4(output O, input I0, input I1, input I2, input I3);
  parameter [15:0] INIT = 0;
  specify
    (I0 => O) = 200;
    (I1 => O) = 200;
    (I2 => O) = 200;
    (I3 => O) = 200;
  endspecify
endmodule
(* abc9_lut=3 *)
module LUT5(output O, input I0, input I1, input I2, input I3, input I4);
  parameter [31:0] INIT = 0;
  specify
    (I0 => O) = 200;
    (I1 => O) = 200;
    (I2 => O) = 200;
    (I3 => O) = 200;
    (I4 => O) = 200;
  endspecify
endmodule
(* abc9_lut=5 *)
module LUT6(output O, input I0, input I1, input I2, input I3, input I4, input I5);
  parameter [63:0] INIT = 0;
  specify
    (I0 => O) = 200;
    (I1 => O) = 200;
    (I2 => O) = 200;
    (I3 => O) = 200;
    (I4 => O) = 200;
    (I5 => O) = 200;
  endspecify
endmodule
