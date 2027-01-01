-- ============================================================================
-- FFT 1024 bodu (radix 2, decimace v case) se dvema realnymi vstupy najednou.
--
-- Vstup a tvori realnou cast, vstup b imaginarni cast. Spektra obou signalu se
-- oddeli az v PC:  A(k) = (Z(k) + Z*(N-k)) / 2,  B(k) = (Z(k) - Z*(N-k)) / 2j
--
-- Postup: start -> 1024 vzorku s Hannovym oknem -> vypocet -> pamet vysledku.
-- Vypocet: 10 stupnu x 512 motylku x 5 taktu = 25 600 taktu, 1,02 ms pri 25 MHz.
-- Vzorky, ktere prijdou behem vypoctu, se do spektra nezapocitaji.
--
-- Formaty: vstup Q2.16, vnitrne Q3.22 (25 bitu), koeficienty Q2.16 (18 bitu),
-- soucin se tedy vejde do jednoho DSP48E1. Kazdy stupen deli dvema, takze
-- vysledek je DFT / 1024 a nemuze pretect.
-- ============================================================================
library IEEE;
use IEEE.STD_LOGIC_1164.ALL;
use IEEE.NUMERIC_STD.ALL;
use IEEE.MATH_REAL.ALL;
use work.dsp_constants_and_types.all;

entity fft_block is
    port (
        clk     : in  std_logic;
        reset_n : in  std_logic;
        start   : in  std_logic;                      -- pulz: zacni sbirat novych 1024 vzorku
        valid   : in  std_logic;                      -- pulz: a_in a b_in plati
        a_in    : in  fix_point;
        b_in    : in  fix_point;
        done    : out std_logic;                      -- pulz: vysledek je v pameti
        -- cteni vysledku v hodinove domene procesoru, zpozdeni 1 takt
        rd_clk  : in  std_logic;
        rd_addr : in  unsigned(9 downto 0);
        rd_re   : out signed(24 downto 0);
        rd_im   : out signed(24 downto 0)
    );
end entity;

architecture rtl of fft_block is
    constant LOG_N : integer := 10;
    constant N     : integer := 2**LOG_N;
    constant WD    : integer := 25;                   -- data Q3.22
    constant WC    : integer := 18;                   -- koeficienty Q2.16

    subtype slovo is std_logic_vector(2*WD-1 downto 0);
    type pamet_t is array (0 to N-1)   of slovo;
    type okno_t  is array (0 to N-1)   of signed(WC-1 downto 0);
    type koef_t  is array (0 to N/2-1) of std_logic_vector(2*WC-1 downto 0);

    function koef(r : real) return signed is
    begin
        return to_signed(integer(floor(r * 65536.0 + 0.5)), WC);
    end function;

    function init_okno return okno_t is
        variable v : okno_t;
    begin
        for i in v'range loop
            v(i) := koef(0.5 - 0.5 * cos(MATH_2_PI * real(i) / real(N)));
        end loop;
        return v;
    end function;

    function init_koef return koef_t is
        variable v : koef_t;
    begin
        for i in v'range loop
            v(i) := std_logic_vector(koef(cos(MATH_2_PI * real(i) / real(N)))) &
                    std_logic_vector(koef(-sin(MATH_2_PI * real(i) / real(N))));
        end loop;
        return v;
    end function;

    function bit_reverse(a : unsigned(LOG_N-1 downto 0)) return unsigned is
        variable v : unsigned(LOG_N-1 downto 0);
    begin
        for i in a'range loop v(i) := a(LOG_N-1-i); end loop;
        return v;
    end function;

    -- omezeni vstupu na Q2.16
    function sat18(v : fix_point) return signed is
    begin
        if v > 131071 then     return to_signed(131071, WC);
        elsif v < -131072 then return to_signed(-131072, WC);
        else                   return resize(v, WC);
        end if;
    end function;

    -- vzorek krat okno: Q2.16 * Q2.16 = Q4.32, zaokrouhleno na Q3.22
    function okenko(v, w : signed(WC-1 downto 0)) return signed is
        variable p : signed(2*WC-1 downto 0);
    begin
        p := v * w + 512;
        return resize(shift_right(p, 10), WD);
    end function;

    -- (a * 2^16 + p) / 2^17 se zaokrouhlenim
    function secti(a : signed(WD-1 downto 0); p : signed(WD+WC downto 0)) return signed is
        variable s : signed(WD+WC+1 downto 0);
    begin
        s := shift_left(resize(a, s'length), 16) + resize(p, s'length) + 65536;
        return resize(shift_right(s, 17), WD);
    end function;

    constant OKNO_ROM : okno_t := init_okno;
    constant KOEF_ROM : koef_t := init_koef;

    signal ram_prac, ram_vysl : pamet_t := (others => (others => '0'));
    attribute ram_style : string;
    attribute ram_style of ram_prac : signal is "block";
    attribute ram_style of ram_vysl : signal is "block";

    type stav_t is (KLID, SBER, CTI_A, CTI_B, NASOB, ZAPIS_A, ZAPIS_B, KOPIE);
    signal stav   : stav_t := KLID;
    signal stupen : integer range 0 to LOG_N-1 := 0;
    signal motyl  : unsigned(LOG_N-2 downto 0) := (others => '0');
    signal cnt    : unsigned(LOG_N-1 downto 0) := (others => '0');
    signal cnt_d  : unsigned(LOG_N-1 downto 0) := (others => '0');
    signal kopie_we, posledni : std_logic := '0';

    signal adr_a, adr_b, radr, wadr : unsigned(LOG_N-1 downto 0);
    signal adr_w  : unsigned(LOG_N-2 downto 0);
    signal we     : std_logic;
    signal wdat, q, q_vysl : slovo := (others => '0');
    signal okno_q : signed(WC-1 downto 0) := (others => '0');
    signal koef_q : std_logic_vector(2*WC-1 downto 0) := (others => '0');
    signal a_re, a_im : signed(WD-1 downto 0) := (others => '0');
    signal p_re, p_im : signed(WD+WC downto 0) := (others => '0');
begin
    ---------------------------------------------------------------------------
    -- Adresy motylku: horni a dolni prvek se lisi jen v bitu cislo "stupen"
    ---------------------------------------------------------------------------
    process (motyl, stupen)
        variable a : unsigned(LOG_N-1 downto 0);
        variable w : unsigned(LOG_N-2 downto 0);
    begin
        a := (others => '0');
        w := (others => '0');
        for i in 0 to LOG_N-2 loop
            if i < stupen then
                a(i) := motyl(i);
                w(LOG_N-1-stupen+i) := motyl(i);
            else
                a(i+1) := motyl(i);
            end if;
        end loop;
        adr_a <= a;
        a(stupen) := '1';
        adr_b <= a;
        adr_w <= w;
    end process;

    ---------------------------------------------------------------------------
    -- Pracovni pamet: jeden zapis a jedno cteni v taktu
    ---------------------------------------------------------------------------
    radr <= cnt when stav = KOPIE else adr_b when stav = CTI_B else adr_a;
    we   <= '1' when (stav = SBER and valid = '1') or stav = ZAPIS_A or stav = ZAPIS_B else '0';
    wadr <= bit_reverse(cnt) when stav = SBER else adr_a when stav = ZAPIS_A else adr_b;
    wdat <= std_logic_vector(okenko(sat18(a_in), okno_q)) & std_logic_vector(okenko(sat18(b_in), okno_q)) when stav = SBER else
            std_logic_vector(secti(a_re,  p_re))          & std_logic_vector(secti(a_im,  p_im))          when stav = ZAPIS_A else
            std_logic_vector(secti(a_re, -p_re))          & std_logic_vector(secti(a_im, -p_im));

    process (clk)
    begin
        if rising_edge(clk) then
            if we = '1' then ram_prac(to_integer(wadr)) <= wdat; end if;
            q      <= ram_prac(to_integer(radr));
            okno_q <= OKNO_ROM(to_integer(cnt));       -- vzorky chodi nejvys jednou za 17 taktu
            koef_q <= KOEF_ROM(to_integer(adr_w));
        end if;
    end process;

    ---------------------------------------------------------------------------
    -- Rizeni
    ---------------------------------------------------------------------------
    process (clk)
        variable b_re, b_im : signed(WD-1 downto 0);
        variable w_re, w_im : signed(WC-1 downto 0);
    begin
        if rising_edge(clk) then
            done     <= posledni;
            posledni <= '0';
            kopie_we <= '0';
            cnt_d    <= cnt;
            if reset_n = '0' then
                stav <= KLID;
                cnt  <= (others => '0');
            elsif start = '1' then                     -- start plati v kazdem stavu
                stav   <= SBER;
                cnt    <= (others => '0');
                motyl  <= (others => '0');
                stupen <= 0;
            else
                case stav is
                    when KLID => null;
                    when SBER =>
                        if valid = '1' then
                            cnt <= cnt + 1;
                            if cnt = N-1 then stav <= CTI_A; end if;
                        end if;
                    when CTI_A => stav <= CTI_B;
                    when CTI_B =>
                        a_re <= signed(q(2*WD-1 downto WD));
                        a_im <= signed(q(WD-1 downto 0));
                        stav <= NASOB;
                    when NASOB =>
                        b_re := signed(q(2*WD-1 downto WD));
                        b_im := signed(q(WD-1 downto 0));
                        w_re := signed(koef_q(2*WC-1 downto WC));
                        w_im := signed(koef_q(WC-1 downto 0));
                        p_re <= resize(b_re * w_re, WD+WC+1) - resize(b_im * w_im, WD+WC+1);
                        p_im <= resize(b_re * w_im, WD+WC+1) + resize(b_im * w_re, WD+WC+1);
                        stav <= ZAPIS_A;
                    when ZAPIS_A => stav <= ZAPIS_B;
                    when ZAPIS_B =>
                        motyl <= motyl + 1;
                        stav  <= CTI_A;
                        if motyl = N/2-1 then
                            if stupen = LOG_N-1 then stav <= KOPIE;
                            else stupen <= stupen + 1;
                            end if;
                        end if;
                    when KOPIE =>
                        kopie_we <= '1';
                        cnt      <= cnt + 1;
                        if cnt = N-1 then
                            stav     <= KLID;
                            posledni <= '1';
                        end if;
                end case;
            end if;
        end if;
    end process;

    ---------------------------------------------------------------------------
    -- Pamet vysledku: zapis v domene filtru, cteni v domene procesoru
    ---------------------------------------------------------------------------
    process (clk)
    begin
        if rising_edge(clk) then
            if kopie_we = '1' then ram_vysl(to_integer(cnt_d)) <= q; end if;
        end if;
    end process;

    process (rd_clk)
    begin
        if rising_edge(rd_clk) then
            q_vysl <= ram_vysl(to_integer(rd_addr));
        end if;
    end process;
    rd_re <= signed(q_vysl(2*WD-1 downto WD));
    rd_im <= signed(q_vysl(WD-1 downto 0));
end architecture;
