-- ============================================================================
-- Simulace top_level bez desky.
-- Block Design s procesorem nahrazuje model, ktery se chova jako firmware:
-- zapise x a d, nastavi valid, ceka na zmenu citace "hotovo" a precte y a e.
-- Navic precte vysledek hned po zapisu, aby bylo videt, proc se cekat musi.
--
-- Od vzorku FFT_OD sbira FFT blok spektrum, na konci se precte stejne jako ve firmwaru.
-- spektrum.txt : "re im"
--
-- vstup.txt : "x d"          vystup.txt : "y e y_hned doba_ns"
-- ============================================================================
library ieee;
use ieee.std_logic_1164.all;
entity clk_wiz_0 is
    port (clk_in1_p, clk_in1_n, reset : in std_logic;
          clk_out1, clk_out2, clk_out3, clk_out4, locked : out std_logic);
end entity;
architecture sim of clk_wiz_0 is
    signal c100, c200, c25, c125 : std_logic := '0';
begin
    c100 <= not c100 after 5 ns;   clk_out1 <= c100;
    c200 <= not c200 after 2.5 ns; clk_out2 <= c200;
    c25  <= not c25  after 20 ns;  clk_out3 <= c25;
    c125 <= not c125 after 4 ns;   clk_out4 <= c125;
    locked <= '0', '1' after 200 ns;
end architecture;

library ieee;
use ieee.std_logic_1164.all;
entity oled_filter_status is
    generic (REFRESH_DIV : integer := 1);
    port (clk, rstn, btnC, btnD, btnU : in std_logic;
          alg_sel : in std_logic_vector(1 downto 0);
          input_valid, output_valid, filter_busy, metrics_valid, freeze : in std_logic;
          oled_sdin, oled_sclk, oled_dc, oled_res, oled_vbat, oled_vdd : out std_logic;
          led : out std_logic_vector(7 downto 0));
end entity;
architecture sim of oled_filter_status is
begin
    led <= (others => '0');
end architecture;

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use std.env.all;
entity genesys2_radar_filter_wrapper is
    port (
        clk_125M, clk_200M, sys_rst_n : in std_logic;
        control_from_mb_tri_o, x_sample_from_mb_tri_o, d_sample_from_mb_tri_o : out std_logic_vector(31 downto 0);
        y_result_to_mb_tri_i, e_result_to_mb_tri_i, status_to_mb_tri_i : in std_logic_vector(31 downto 0);
        ddr3_sdram_addr : out std_logic_vector(14 downto 0);
        ddr3_sdram_ba : out std_logic_vector(2 downto 0);
        ddr3_sdram_cas_n, ddr3_sdram_ras_n, ddr3_sdram_reset_n, ddr3_sdram_we_n : out std_logic;
        ddr3_sdram_ck_n, ddr3_sdram_ck_p, ddr3_sdram_cke, ddr3_sdram_cs_n, ddr3_sdram_odt : out std_logic_vector(0 to 0);
        ddr3_sdram_dm : out std_logic_vector(3 downto 0);
        ddr3_sdram_dq : inout std_logic_vector(31 downto 0);
        ddr3_sdram_dqs_n, ddr3_sdram_dqs_p : inout std_logic_vector(3 downto 0);
        eth_mdio_mdc_mdc : out std_logic;
        eth_mdio_mdc_mdio_io : inout std_logic;
        eth_rgmii_rd : in std_logic_vector(3 downto 0);
        eth_rgmii_rx_ctl, eth_rgmii_rxc : in std_logic;
        eth_rgmii_td : out std_logic_vector(3 downto 0);
        eth_rgmii_tx_ctl, eth_rgmii_txc : out std_logic;
        phy_reset_out_tri_o : out std_logic_vector(0 to 0);
        usb_uart_rxd : in std_logic;
        usb_uart_txd : out std_logic);
end entity;
architecture sim of genesys2_radar_filter_wrapper is
begin
    process
        file f_in  : text open read_mode  is "vstup.txt";
        file f_out : text open write_mode is "vystup.txt";
        file f_fft : text open write_mode is "spektrum.txt";
        constant FFT_OD : integer := 300;
        variable n      : integer := 0;
        variable l, o   : line;
        variable a, b   : integer;
        variable y_hned : integer;
        variable pred   : std_logic_vector(15 downto 0);
        variable t0     : time;

        procedure takty(n : positive) is
        begin
            for i in 1 to n loop wait until rising_edge(clk_125M); end loop;
        end procedure;

        -- jeden zapis pres AXI trva procesoru radove 10 taktu
        procedure vzorek(x, d : integer) is
        begin
            pred := status_to_mb_tri_i(15 downto 0);
            x_sample_from_mb_tri_o <= std_logic_vector(to_signed(x, 32)); takty(10);
            d_sample_from_mb_tri_o <= std_logic_vector(to_signed(d, 32)); takty(10);
            control_from_mb_tri_o(0) <= '1'; t0 := now;                   takty(10);
            control_from_mb_tri_o(0) <= '0';                              takty(10);
            y_hned := to_integer(signed(y_result_to_mb_tri_i));
            while status_to_mb_tri_i(15 downto 0) = pred loop
                takty(1);
                assert now - t0 < 10 us report "Filtr neodpovida" severity failure;
            end loop;
        end procedure;
    begin
        control_from_mb_tri_o  <= (others => '0');
        x_sample_from_mb_tri_o <= (others => '0');
        d_sample_from_mb_tri_o <= (others => '0');
        wait until sys_rst_n = '1';
        takty(100);

        -- stejny postup jako filter_reset() ve firmwaru
        control_from_mb_tri_o(1) <= '1'; takty(10);
        control_from_mb_tri_o(1) <= '0'; takty(10);
        for i in 1 to 16 loop vzorek(0, 0); end loop;

        while not endfile(f_in) loop
            readline(f_in, l); read(l, a); read(l, b);
            if n = FFT_OD then
                control_from_mb_tri_o(3) <= '1'; takty(10);
                control_from_mb_tri_o(3) <= '0'; takty(10);
                assert status_to_mb_tri_i(19) = '0' report "Spektrum hlasi hotovo moc brzy" severity failure;
            end if;
            n := n + 1;
            vzorek(a, b);
            write(o, integer'image(to_integer(signed(y_result_to_mb_tri_i))) & " " &
                     integer'image(to_integer(signed(e_result_to_mb_tri_i))) & " " &
                     integer'image(y_hned) & " " & integer'image((now - t0) / 1 ns));
            writeline(f_out, o);
        end loop;
        t0 := now;
        while status_to_mb_tri_i(19) = '0' loop
            takty(1);
            assert now - t0 < 3 ms report "FFT blok neodpovida" severity failure;
        end loop;
        for k in 0 to 1023 loop
            control_from_mb_tri_o(25 downto 16) <= std_logic_vector(to_unsigned(k, 10));
            control_from_mb_tri_o(5) <= '1';
            loop
                takty(1);
                exit when unsigned(status_to_mb_tri_i(29 downto 20)) = k;
            end loop;
            write(o, integer'image(to_integer(signed(y_result_to_mb_tri_i))) & " " &
                     integer'image(to_integer(signed(e_result_to_mb_tri_i))));
            writeline(f_fft, o);
        end loop;
        control_from_mb_tri_o <= (others => '0'); takty(3);
        assert to_integer(signed(e_result_to_mb_tri_i)) /= 0 report "Registr e se nevratil" severity warning;
        file_close(f_fft);
        report "KONEC TESTU";
        file_close(f_out);
        finish;
    end process;
end architecture;
