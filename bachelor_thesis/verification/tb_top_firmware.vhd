-- Testbench celeho top_level. Procesor nahrazuje model_procesoru.vhd.
library ieee;
use ieee.std_logic_1164.all;
entity tb_top_firmware is
end entity;
architecture sim of tb_top_firmware is
begin
    dut : entity work.top_level
        port map (
            sysclk_p => '0', sysclk_n => '1', cpu_resetn => '1',
            btnc => '0', btnd => '0', btnu => '0', sw => (others => '0'),
            usb_uart_rxd => '1', eth_int_b => '1', eth_pme_b => '1',
            eth_rxck => '0', eth_rxctl => '0', eth_rxd => (others => '0'),
            led => open, oled_sdin => open, oled_sclk => open, oled_dc => open,
            oled_res => open, oled_vbat => open, oled_vdd => open,
            ddr3_sdram_addr => open, ddr3_sdram_ba => open, ddr3_sdram_cas_n => open,
            ddr3_sdram_ck_n => open, ddr3_sdram_ck_p => open, ddr3_sdram_cke => open,
            ddr3_sdram_cs_n => open, ddr3_sdram_dm => open, ddr3_sdram_dq => open,
            ddr3_sdram_dqs_n => open, ddr3_sdram_dqs_p => open, ddr3_sdram_odt => open,
            ddr3_sdram_ras_n => open, ddr3_sdram_reset_n => open, ddr3_sdram_we_n => open,
            usb_uart_txd => open, eth_mdc => open, eth_mdio => open, ETH_PHYRST_N => open,
            eth_txck => open, ETH_TX_EN => open, eth_txd => open);
end architecture;
