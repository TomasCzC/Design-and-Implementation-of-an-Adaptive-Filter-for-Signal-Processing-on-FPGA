# Nahraje bitstream a test filtru do desky (pouzit az v laboratori).
#   xsdb.bat nahraj_test.tcl          prvni test, program v BRAM
#   xsdb.bat nahraj_test.tcl ddr      stejny test, program v DDR3
# Predtim otevri terminal na COM portu desky: 115200 Bd, 8 bitu, bez parity, 1 stop bit.
set pamet [expr {[llength $argv] > 0 ? [lindex $argv 0] : "bram"}]
set elf   C:/fpga/hotove/test_filtru_$pamet.elf
if {![file exists $elf]} { error "Chybi $elf" }

connect
fpga -file C:/fpga/build/top_level.bit
after 2000
targets -set -nocase -filter {name =~ "*microblaze*#0*"}
rst -processor
dow $elf
con
puts "Test bezi ($pamet), sleduj terminal."
