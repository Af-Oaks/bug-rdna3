# MB-046 — fixed-allocation cross-lane LDS stride control

Freeze before GPU execution: copy MB-045 and reserve the highest array element
at index 4095 (outside every lane's indexed element, maximum 4032) by having
lane zero write runtime `pc.count`, synchronize, and all lanes read the value.
Add the difference between the read and `pc.count` to the output once. This
attempts to force the same 16,384-byte LDS allocation at every stride without
changing the four load/four store work loop. It adds entry work and a common
barrier; it is not a matched barrier-cost control. Inactive lanes still reach
all barriers. The predeclared acceptance gate is 16,384 bytes LDS per workgroup,
four stores and four loads in the work loop, two exact readbacks and rejection
of all 65 active outputs for the existing next-but-one neighbor fault. Test
strides 1, 2, 4, 8, 16, 32, 64 across the five MB-045 compiler/wave slots;
fault and runner controls are tested at stride 1 only. If allocation or code
is optimized away, record failure; do not alter the gate after seeing results.
The source still changes addresses with stride, and fixed allocation does not
establish identical occupancy, physical banks, equal compiler work, or timing.
