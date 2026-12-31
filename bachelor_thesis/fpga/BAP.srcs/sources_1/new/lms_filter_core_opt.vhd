-- ============================================================================
-- lms_filter_core_opt.vhd
-- LMS filtr s upravenymi formaty:  data Q2.16 (18 bitu), vahy Q2.23 (25 bitu)
--
-- Rozhrani je stejne jako u lms_filter_core (Q16.16), protoze Q2.16 ma stejny
-- pocet desetinnych bitu. Vstup se jen orizne na rozsah -2 az 2.
--
-- Rozdily proti puvodnimu jadru:
--   1. nasobeni vaha * vzorek je 25 x 18 bitu (velikost DSP48E1)
--   2. scita se v plne presnosti a zaokrouhli se az vysledek
--   3. oprava vahy se zaokrouhluje, neorezava se dolu
-- ============================================================================
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.dsp_constants_and_types.all;

entity lms_filter_core_opt is
    generic (
        NUM_TAPS : integer := 16
    );
    port (
        clk          : in  std_logic;
        reset_n      : in  std_logic;
        mu           : in  fix_point;
        num_taps_cfg : in  integer range 1 to NUM_TAPS;
        x_in         : in  fix_point;
        d_in         : in  fix_point;
        valid_in     : in  std_logic;
        y_out        : out fix_point;
        e_out        : out fix_point;
        w_out_addr   : out integer range 0 to NUM_TAPS-1;
        w_out_data   : out fix_point;
        valid_out    : out std_logic;
        init_weights : in  std_logic;
        freeze       : in  std_logic
    );
end entity;

architecture rtl of lms_filter_core_opt is

    constant D_W    : integer := 18;   -- data Q2.16
    constant D_FRAC : integer := 16;
    constant W_W    : integer := 25;   -- vahy Q2.23
    constant W_FRAC : integer := 23;

    subtype data_t   is signed(D_W-1 downto 0);
    subtype weight_t is signed(W_W-1 downto 0);
    type data_array_t   is array (0 to NUM_TAPS-1) of data_t;
    type weight_array_t is array (0 to NUM_TAPS-1) of weight_t;

    -- omezi cislo na sirku "bits" (saturace)
    function saturate(a : signed; bits : positive) return signed is
        variable hi : signed(a'length-1 downto 0) := (others => '0');
        variable v  : signed(a'length-1 downto 0) := a;
    begin
        hi(bits-2 downto 0) := (others => '1');
        if v > hi then
            v := hi;
        elsif v < not hi then
            v := not hi;
        end if;
        return resize(v, bits);
    end function;

    -- posun doprava se zaokrouhlenim na nejblizsi hodnotu
    function round_shift(a : signed; n : positive) return signed is
        variable v : signed(a'length downto 0) := resize(a, a'length+1);
    begin
        v := v + shift_left(to_signed(1, a'length+1), n-1);
        return shift_right(v, n);
    end function;

    signal x_hist : data_array_t   := (others => (others => '0'));
    signal w      : weight_array_t := (others => (others => '0'));
    signal y_reg  : data_t := (others => '0');
    signal e_reg  : data_t := (others => '0');
    signal busy   : std_logic := '0';
    signal tap    : integer range 0 to NUM_TAPS-1 := 0;

begin

    process(clk, reset_n)
        variable x_next : data_array_t;
        variable acc    : signed(W_W+D_W+7 downto 0);     -- soucet az 256 clenu
        variable y_v    : data_t;
        variable mu_e   : signed(2*D_W-1 downto 0);
        variable delta  : signed(3*D_W-1 downto 0);
        variable w_new  : signed(3*D_W downto 0);
    begin
        if reset_n = '0' then
            x_hist     <= (others => (others => '0'));
            w          <= (others => (others => '0'));
            y_reg      <= (others => '0');
            e_reg      <= (others => '0');
            busy       <= '0';
            tap        <= 0;
            valid_out  <= '0';
            w_out_addr <= 0;
            w_out_data <= (others => '0');

        elsif rising_edge(clk) then
            valid_out <= '0';

            if init_weights = '1' then
                w <= (others => (others => '0'));
            end if;

            if valid_in = '1' and busy = '0' then
                -- 1) nova historie, vystup y a chyba e
                x_next(1 to NUM_TAPS-1) := x_hist(0 to NUM_TAPS-2);
                x_next(0) := saturate(x_in, D_W);

                acc := (others => '0');
                for i in 0 to NUM_TAPS-1 loop
                    if i < num_taps_cfg then
                        acc := acc + w(i) * x_next(i);
                    end if;
                end loop;

                y_v := saturate(round_shift(acc, W_FRAC), D_W);

                x_hist <= x_next;
                y_reg  <= y_v;
                e_reg  <= saturate(resize(saturate(d_in, D_W), D_W+1)
                                   - resize(y_v, D_W+1), D_W);
                tap    <= 0;
                busy   <= '1';

            elsif busy = '1' then
                -- 2) uceni: v kazdem taktu jedna vaha,  w = w + mu*e*x
                if freeze = '0' then
                    mu_e  := saturate(mu, D_W) * e_reg;          -- 32 des. bitu
                    delta := mu_e * x_hist(tap);                 -- 48 des. bitu
                    w_new := resize(delta, w_new'length)
                             + shift_left(resize(w(tap), w_new'length),
                                          3*D_FRAC - W_FRAC);
                    w(tap) <= saturate(round_shift(w_new, 3*D_FRAC - W_FRAC), W_W);
                end if;

                w_out_addr <= tap;
                w_out_data <= resize(shift_right(w(tap), W_FRAC-D_FRAC), DATA_WIDTH);

                if tap = num_taps_cfg - 1 then
                    tap       <= 0;
                    busy      <= '0';
                    valid_out <= '1';
                else
                    tap <= tap + 1;
                end if;
            end if;
        end if;
    end process;

    y_out <= resize(y_reg, DATA_WIDTH);
    e_out <= resize(e_reg, DATA_WIDTH);

end architecture;
