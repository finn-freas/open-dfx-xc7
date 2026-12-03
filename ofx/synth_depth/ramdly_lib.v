(* abc9_box, lib_whitebox *)
module SD_RAMDLY(input A, output Y);
  assign Y = A;
  specify
    (A => Y) = 2150;
  endspecify
endmodule
