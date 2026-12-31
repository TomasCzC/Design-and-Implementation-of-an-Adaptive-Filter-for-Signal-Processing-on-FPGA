library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.dsp_constants_and_types.all;

entity tb_lms_basic is
end entity;

architecture sim of tb_lms_basic is
    signal clk       : std_logic := '0';
    signal reset_n   : std_logic := '0';
    signal valid_in  : std_logic := '0';
    signal valid_out : std_logic;
    signal x_in      : fix_point := FIX_ZERO;
    signal d_in      : fix_point := FIX_ZERO;
    signal y_out     : fix_point;
    signal e_out     : fix_point;
    signal finished  : boolean := false;
begin
    clk <= not clk after 20 ns when not finished;   -- 25 MHz

    dut : entity work.lms_filter_core
        generic map (NUM_TAPS => 16)
        port map (
            clk => clk, reset_n => reset_n,
            mu => FIX_HALF, num_taps_cfg => 16,      -- mu = 0.5
            x_in => x_in, d_in => d_in, valid_in => valid_in,
            y_out => y_out, e_out => e_out,
            w_out_addr => open, w_out_data => open,
            valid_out => valid_out,
            init_weights => '0', freeze => '0'
        );

    stim : process
        -- posle jeden vzorek, pocka na vysledek a porovna ho
        procedure check_sample(x, d, y_exp, e_exp : fix_point) is
        begin
            x_in <= x;
            d_in <= d;
            valid_in <= '1';
            wait until rising_edge(clk);
            valid_in <= '0';
            wait until rising_edge(clk) and valid_out = '1';
            report "y=" & integer'image(to_integer(y_out)) &
                   " e=" & integer'image(to_integer(e_out));
            assert y_out = y_exp report "SPATNE y" severity error;
            assert e_out = e_exp report "SPATNE e" severity error;
        end procedure;
    begin
        wait for 100 ns;
        reset_n <= '1';
        wait until rising_edge(clk);

        --            x        d        ocekavane y  ocekavane e
        check_sample(FIX_ONE, FIX_ONE, FIX_ZERO,    FIX_ONE);
        -- UKOL: spocitej na papire a dopln 2. a 3. vzorek (x = 1, d = 1)

        report "KONEC TESTU";
        finished <= true;
        wait;
    end process;
end architecture;
