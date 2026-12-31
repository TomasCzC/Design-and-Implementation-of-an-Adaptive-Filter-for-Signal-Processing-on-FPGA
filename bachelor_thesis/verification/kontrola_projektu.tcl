# Otevre KOPII projektu ve Vivadu a vypise stav IP jader a jejich licenci.
# Puvodni BAP.xpr v repozitari se nemeni.
#   vivado.bat -mode batch -source kontrola_projektu.tcl
set here  [file normalize [file dirname [info script]]]
set src   [file normalize $here/../fpga]
set kopie C:/fpga/bap_2026
set desky C:/fpga/vivado-boards/new/board_files

if {[file exists $kopie]} { error "Slozka $kopie uz existuje. Prejmenuj ji nebo smaz a spust skript znovu." }
file mkdir $kopie
foreach f {BAP.xpr BAP.srcs init} { file copy $src/$f $kopie/$f }
if {[file exists $desky]} { set_param board.repoPaths [list $desky] } else { puts "POZOR: chybi soubory desky ($desky)" }

open_project $kopie/BAP.xpr
puts "KONTROLA cip:   [get_property PART [current_project]]"
puts "KONTROLA deska: [get_property BOARD_PART [current_project]]"
foreach f [get_files] { if {![file exists $f]} { puts "KONTROLA chybi soubor: $f" } }
foreach ip [get_ips -quiet -all] {
    if {[get_property IS_LOCKED $ip]} { puts "KONTROLA zamcene IP: $ip ([get_property IPDEF $ip])" }
}
report_ip_status -license_status -file $kopie/ip_status.txt
puts "KONTROLA HOTOVO, podrobnosti: $kopie/ip_status.txt"
close_project
