# Nahraje bitstream a program do desky.
#   xsdb.bat nahraj_test.tcl kontrola   doma bez desky: jsou soubory na miste a bezi hw_server?
#   xsdb.bat nahraj_test.tcl bram       1. test filtru, program ve vnitrni pameti
#   xsdb.bat nahraj_test.tcl ddr        2. stejny test, program v DDR3
#   xsdb.bat nahraj_test.tcl udp        3. Ethernet, program radar_udp
# Predtim otevri terminal na COM portu desky: 115200 Bd, 8 bitu, bez parity, 1 stop bit.
set co  [expr {[llength $argv] > 0 ? [lindex $argv 0] : "bram"}]
set bit C:/fpga/build/top_level.bit
array set elf {
    bram C:/fpga/hotove/test_filtru_bram.elf
    ddr  C:/fpga/hotove/test_filtru_ddr.elf
    udp  C:/fpga/hotove/radar_udp.elf
}

if {$co eq "kontrola"} {
    set chybi 0
    foreach f [list $bit $elf(bram) $elf(ddr) $elf(udp)] {
        if {[file exists $f]} { puts "OK     $f" } else { puts "CHYBI  $f"; incr chybi }
    }
    connect
    puts "OK     hw_server bezi"
    set t [targets]
    puts [expr {[string trim $t] eq "" ? "Deska neni pripojena, doma je to v poradku." : $t}]
    puts [expr {$chybi ? "CHYBA: chybi $chybi souboru" : "VSE PRIPRAVENO"}]
    exit $chybi
}

if {![info exists elf($co)]} { puts "CHYBA: neznama volba $co, pouzij kontrola, bram, ddr nebo udp"; exit 1 }
foreach f [list $bit $elf($co)] { if {![file exists $f]} { puts "CHYBA: chybi $f"; exit 1 } }

connect
fpga -file $bit
after 2000
targets -set -nocase -filter {name =~ "*microblaze*#0*"}
rst -processor
dow $elf($co)
con
puts "Program bezi ($co), sleduj terminal."
exit
