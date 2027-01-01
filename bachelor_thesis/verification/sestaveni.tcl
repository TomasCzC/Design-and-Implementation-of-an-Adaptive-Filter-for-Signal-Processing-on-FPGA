# ============================================================================
# Sestavi cely navrh pro desku ve Vivadu 2026.1 z ciste kopie repozitare.
#   vivado.bat -mode batch -source sestaveni.tcl
# Potrebuje: soubory desky v C:/fpga/vivado-boards a licenci na TEMAC (staci zkusebni)
# Vystup:    C:/fpga/build/top_level.bit, C:/fpga/build/bap.xsa, reporty v ../results
# ============================================================================
set here [file normalize [file dirname [info script]]]
set src  [file normalize $here/../fpga]
set res  [file normalize $here/../results]
set b    C:/fpga/build
set bd   genesys2_radar_filter
set desky C:/fpga/vivado-boards/new/board_files

proc krok {t} { puts "KROK [clock format [clock seconds] -format %H:%M:%S] $t" }

if {[file exists $b]}      { error "Slozka $b uz existuje. Smaz ji a spust skript znovu." }
if {![file exists $desky]} { error "Chybi soubory desky: $desky" }
set_param board.repoPaths [list $desky]

krok "1/6 kopie projektu"
file mkdir $b
foreach f {BAP.xpr BAP.srcs init} { file copy $src/$f $b/$f }
open_project $b/BAP.xpr

krok "2/6 aktualizace IP jader"
open_bd_design [get_files $bd.bd]
upgrade_ip [get_ips]
foreach ip [get_ips] { if {[get_property IS_LOCKED $ip]} { puts "POZOR: $ip zustalo zamcene" } }

krok "3/6 signal hotovo (druhy kanal GPIO)"
set_property -dict {CONFIG.C_IS_DUAL 1 CONFIG.C_GPIO2_WIDTH 32 CONFIG.C_ALL_INPUTS_2 1} [get_bd_cells control_from_mb]
create_bd_intf_port -mode Master -vlnv xilinx.com:interface:gpio_rtl:1.0 status_to_mb
connect_bd_intf_net [get_bd_intf_pins control_from_mb/GPIO2] [get_bd_intf_ports status_to_mb]
validate_bd_design
save_bd_design
generate_target all [get_files $bd.bd]
set wrapper [make_wrapper -files [get_files $bd.bd] -top]
if {[llength [get_files -quiet ${bd}_wrapper.vhd]] == 0} { add_files -norecurse $wrapper }
set fft $b/BAP.srcs/sources_1/new/fft_block.vhd
if {[llength [get_files -quiet fft_block.vhd]] == 0} { add_files -norecurse $fft; set_property file_type {VHDL 2008} [get_files fft_block.vhd] }
set_property top top_level [current_fileset]
update_compile_order -fileset sources_1

krok "4/6 synteza"
reset_run synth_1
launch_runs synth_1 -jobs 4
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] ne "100%"} { error "Synteza selhala, viz $b/BAP.runs/synth_1/runme.log" }

krok "5/6 implementace a bitstream"
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} { error "Implementace selhala, viz $b/BAP.runs/impl_1/runme.log" }

krok "6/6 reporty a export"
open_run impl_1
report_utilization    -file $res/system_utilization.txt
report_timing_summary -file $res/system_timing.txt
file copy -force $b/BAP.runs/impl_1/top_level.bit $b/top_level.bit
write_hw_platform -fixed -include_bit -force -file $b/bap.xsa
puts "VYSLEDEK WNS = [get_property STATS.WNS [get_runs impl_1]] ns, WHS = [get_property STATS.WHS [get_runs impl_1]] ns"
puts "VYSLEDEK HOTOVO: $b/top_level.bit a $b/bap.xsa"
