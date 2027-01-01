-- FFT blok proti souboru. vstup.txt: "a b" po 1024 radcich, vystup.txt: "re im takty"
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.textio.all;
use std.env.all;
use work.dsp_constants_and_types.all;
entity tb_fft_block is
end entity;
architecture sim of tb_fft_block is
    signal clk, rd_clk, reset_n, start, valid, done : std_logic := '0';
    signal a, b    : fix_point := FIX_ZERO;
    signal rd_addr : unsigned(9 downto 0) := (others => '0');
    signal re, im  : signed(24 downto 0);
begin
    clk    <= not clk after 20 ns;
    rd_clk <= not rd_clk after 4 ns;
    dut : entity work.fft_block
        port map (clk => clk, reset_n => reset_n, start => start, valid => valid, a_in => a, b_in => b, done => done,
                  rd_clk => rd_clk, rd_addr => rd_addr, rd_re => re, rd_im => im);
    process
        file f_in  : text open read_mode  is "vstup.txt";
        file f_out : text open write_mode is "vystup.txt";
        variable l, o    : line;
        variable va, vb, t : integer;
    begin
        wait for 100 ns; reset_n <= '1';
        while not endfile(f_in) loop
            wait until rising_edge(clk); start <= '1';
            wait until rising_edge(clk); start <= '0';
            for i in 1 to 1024 loop
                readline(f_in, l); read(l, va); read(l, vb);
                a <= to_signed(va, 32); b <= to_signed(vb, 32);
                wait until rising_edge(clk); valid <= '1';
                wait until rising_edge(clk); valid <= '0';
                wait until rising_edge(clk);
            end loop;
            t := 0;
            while done = '0' loop
                wait until rising_edge(clk); t := t + 1;
                valid <= '1' when t mod 20 = 0 else '0';      -- vzorky behem vypoctu nesmi vadit
                assert t < 100000 report "FFT neskoncila" severity failure;
            end loop;
            valid <= '0';
            for i in 0 to 1023 loop
                rd_addr <= to_unsigned(i, 10);
                wait until rising_edge(rd_clk); wait until rising_edge(rd_clk);
                write(o, integer'image(to_integer(re)) & " " & integer'image(to_integer(im)) & " " & integer'image(t));
                writeline(f_out, o);
            end loop;
        end loop;
        report "KONEC TESTU"; file_close(f_out); finish;
    end process;
end architecture;
