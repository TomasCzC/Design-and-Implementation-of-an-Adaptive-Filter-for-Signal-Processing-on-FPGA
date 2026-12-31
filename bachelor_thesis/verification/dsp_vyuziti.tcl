# Spotreba DSP, LUT a casovani obou LMS jader (samostatna synteza, deska neni potreba)
# Spusteni:  vivado.bat -mode batch -source dsp_vyuziti.tcl
set here [file normalize [file dirname [info script]]]
set src  $here/../fpga/BAP.srcs/sources_1/new
set out  $here/../results
file mkdir $out
foreach top {lms_filter_core lms_filter_core_opt} {
    create_project -in_memory -part xc7k325tffg900-2
    read_vhdl -vhdl2008 [list $src/dsp_constants_and_types.vhd $src/$top.vhd]
    synth_design -top $top -part xc7k325tffg900-2 -mode out_of_context -generic NUM_TAPS=16
    create_clock -name clk -period 40.0 [get_ports clk]
    report_utilization    -file $out/${top}_utilization.txt
    report_timing_summary -file $out/${top}_timing.txt
    puts "VYSLEDEK $top: DSP = [llength [get_cells -hier -filter {REF_NAME == DSP48E1}]]"
    close_project
}
