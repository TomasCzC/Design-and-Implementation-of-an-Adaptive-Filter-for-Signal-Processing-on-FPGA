-- Pusti stejna data do puvodniho a noveho LMS jadra.
-- vstup.txt : 1. radek mu, dalsi radky "x d"   (cela cisla Q16.16)
-- vystup.txt: "y_puvodni e_puvodni y_nove e_nove takty"
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use work.dsp_constants_and_types.all;

entity tb_lms_porovnani is
end entity;

architecture sim of tb_lms_porovnani is
    signal clk, reset_n, valid_in : std_logic := '0';
    signal valid_a, valid_b       : std_logic;
    signal mu, x_in, d_in         : fix_point := FIX_ZERO;
    signal y_a, e_a, y_b, e_b     : fix_point;
    signal finished               : boolean := false;
begin
    clk <= not clk after 20 ns when not finished;    -- 25 MHz

    puvodni : entity work.lms_filter_core
        generic map (NUM_TAPS => 16)
        port map (clk => clk, reset_n => reset_n, mu => mu, num_taps_cfg => 16,
                  x_in => x_in, d_in => d_in, valid_in => valid_in,
                  y_out => y_a, e_out => e_a, w_out_addr => open, w_out_data => open,
                  valid_out => valid_a, init_weights => '0', freeze => '0');

    nove : entity work.lms_filter_core_opt
        generic map (NUM_TAPS => 16)
        port map (clk => clk, reset_n => reset_n, mu => mu, num_taps_cfg => 16,
                  x_in => x_in, d_in => d_in, valid_in => valid_in,
                  y_out => y_b, e_out => e_b, w_out_addr => open, w_out_data => open,
                  valid_out => valid_b, init_weights => '0', freeze => '0');

    process
        file f_in  : text open read_mode  is "vstup.txt";
        file f_out : text open write_mode is "vystup.txt";
        variable l, o    : line;
        variable a, b, t : integer;
    begin
        readline(f_in, l); read(l, a);
        mu <= to_signed(a, 32);
        wait for 100 ns;
        reset_n <= '1';
        wait until rising_edge(clk);

        while not endfile(f_in) loop
            readline(f_in, l); read(l, a); read(l, b);
            x_in <= to_signed(a, 32);
            d_in <= to_signed(b, 32);
            valid_in <= '1';
            wait until rising_edge(clk);
            valid_in <= '0';
            t := 0;
            loop
                wait until rising_edge(clk);
                t := t + 1;
                exit when valid_a = '1';
                assert t < 100 report "Filtr neodpovida" severity failure;
            end loop;
            assert valid_b = '1' report "Jadra nedobehla soucasne" severity error;
            write(o, integer'image(to_integer(y_a)) & " " & integer'image(to_integer(e_a)) & " " &
                     integer'image(to_integer(y_b)) & " " & integer'image(to_integer(e_b)) & " " &
                     integer'image(t));
            writeline(f_out, o);
        end loop;
        report "KONEC TESTU";
        finished <= true;
        wait;
    end process;
end architecture;
