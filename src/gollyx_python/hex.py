from array import array

from .star import StarGOL, INC_C1, INC_C2, INC_REF


# Moving-average window for hex boards: a multiple of the 120- and 240-generation cycles they settle into
HEX_MAXDIM = 240


class HexGOL(StarGOL):
    """
    Two-team Generations cellular automaton on a hexagonal torus (the Hex Cup engine).

    Cells are pointy-top hexes in rows, and odd rows sit half a hex to the right ("odd-r" offset
    coordinates), so a cell keeps its (x, y) = (column, row) address and every pattern format of
    StarGOL loads unchanged. Each cell has six neighbors. The row count must be even, so the
    alternating row shift lines up across the top-bottom wrap. Rules, colors, dead-wait phases and
    the stopping check are StarGOL's; this matches the Hex Cup site simulator (hex_life.js).
    """

    def __init__(self, s1=[], s2=[], rows: int = 0, columns: int = 0, maxdim: int = HEX_MAXDIM, **kwargs):
        """
        Args:
            s1, s2, rule_b, rule_s, rule_c, b1, b2, c1, c2, tol_zero, tol_stable: as in StarGOL.
            rows (int): board rows, even and at least 2.
            columns (int): board columns.
            maxdim (int): length of the moving-average window, in generations (default 240).

        Raises:
            ValueError: if rows is odd or below 2, or as StarGOL raises.
        """
        if rows < 2 or rows % 2 != 0:
            raise ValueError(f"HexGOL requires an even number of rows (at least 2), got {rows}")
        super().__init__(s1=s1, s2=s2, rows=rows, columns=columns, maxdim=maxdim, **kwargs)

    def _build_neighbor_table(self, rows, columns):
        """
        Returns:
            array: flat neighbor table, 6 neighbors per cell (upper left, upper right, left, right,
                lower left, lower right), wrapping at the edges. Even rows touch columns x-1 and x in
                the rows above and below; odd rows touch columns x and x+1.
        """
        nt = array('l', [0] * (rows * columns * 6))
        for y in range(rows):
            ym1 = ((y - 1) % rows) * columns
            yy = y * columns
            yp1 = ((y + 1) % rows) * columns
            shift = -1 if y % 2 == 0 else 0
            for x in range(columns):
                base = (yy + x) * 6
                xa = (x + shift) % columns
                xb = (x + shift + 1) % columns
                nt[base] = ym1 + xa
                nt[base + 1] = ym1 + xb
                nt[base + 2] = yy + (x - 1) % columns
                nt[base + 3] = yy + (x + 1) % columns
                nt[base + 4] = yp1 + xa
                nt[base + 5] = yp1 + xb
        return nt

    def _next_generation_logic(self):
        """
        Advance the board one generation, as StarGOL does, over six neighbors per cell.

        Returns:
            dict: get_live_counts() for the new generation.
        """
        state = self._state
        color = self._color
        nt = self._nt
        cb = self._combo_buf
        dirty = self._dirty
        survive = self._survive
        born = self._born
        dc = 0

        live_c1 = self.live_c1
        live_c2 = self.live_c2
        live_ref = self.live_ref

        # Scatter packed alive-neighbor counts, tracking every touched cell
        for cells, inc in ((live_c1, INC_C1), (live_c2, INC_C2), (live_ref, INC_REF)):
            for idx in cells:
                base = idx * 6
                n = nt[base]
                if cb[n] == 0: dirty[dc] = n; dc += 1
                cb[n] += inc
                n = nt[base + 1]
                if cb[n] == 0: dirty[dc] = n; dc += 1
                cb[n] += inc
                n = nt[base + 2]
                if cb[n] == 0: dirty[dc] = n; dc += 1
                cb[n] += inc
                n = nt[base + 3]
                if cb[n] == 0: dirty[dc] = n; dc += 1
                cb[n] += inc
                n = nt[base + 4]
                if cb[n] == 0: dirty[dc] = n; dc += 1
                cb[n] += inc
                n = nt[base + 5]
                if cb[n] == 0: dirty[dc] = n; dc += 1
                cb[n] += inc

        new_c1 = []
        new_c2 = []
        new_ref = []
        dying = []

        # Survive step: dying cells keep state 1 until the dead-wait cycle below,
        # so tiebreaks only see cells that were already in dead-wait
        for cells, own in ((live_c1, 1), (live_c2, 2), (live_ref, 3)):
            for idx in cells:
                p = cb[idx]
                n1 = (p >> 4) & 15
                n2 = (p >> 8) & 15
                if n1 > n2:
                    c = 1
                elif n2 > n1:
                    c = 2
                elif n1 > 0:
                    base = idx * 6
                    dw1 = 0
                    dw2 = 0
                    for m in range(base, base + 6):
                        k = nt[m]
                        if state[k] >= 2:
                            kc = color[k]
                            if kc == 1:
                                dw1 += 1
                            elif kc == 2:
                                dw2 += 1
                    if dw1 > dw2:
                        c = 1
                    elif dw2 > dw1:
                        c = 2
                    else:
                        c = own
                else:
                    c = own

                if survive[p & 15]:
                    if c == 1:
                        new_c1.append(idx)
                    elif c == 2:
                        new_c2.append(idx)
                    else:
                        new_ref.append(idx)
                else:
                    color[idx] = c
                    dying.append(idx)

        # Birth step: touched cells that are fully dead, then clear the counts
        for i in range(dc):
            idx = dirty[i]
            p = cb[idx]
            cb[idx] = 0
            if state[idx] == 0 and born[p & 15]:
                n1 = (p >> 4) & 15
                n2 = (p >> 8) & 15
                if n1 > n2:
                    new_c1.append(idx)
                elif n2 > n1:
                    new_c2.append(idx)
                else:
                    new_ref.append(idx)

        for idx in new_c1:
            state[idx] = 1
            color[idx] = 1
        for idx in new_c2:
            state[idx] = 1
            color[idx] = 2
        for idx in new_ref:
            state[idx] = 1
            color[idx] = 3

        # Dead-wait cycle: the last phase dies, the others advance, the dying enter phase 0
        dw = self._dw
        last = self.ndw - 1
        for idx in dw[last]:
            state[idx] = 0
            color[idx] = 0
        for ph in range(last, 0, -1):
            cells = dw[ph - 1]
            sv = ph + 2
            for idx in cells:
                state[idx] = sv
            dw[ph] = cells
        for idx in dying:
            state[idx] = 2
        dw[0] = dying

        self.live_c1 = new_c1
        self.live_c2 = new_c2
        self.live_ref = new_ref

        return self.get_live_counts()
