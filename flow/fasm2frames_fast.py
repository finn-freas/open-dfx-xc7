import runpy
import sys

from prjxray import bitstream, fasm_assembler

WORD = bitstream.WORD_SIZE_BITS


def enable_feature(self, tile, feature, address, line):
    gridinfo = self.grid.gridinfo_at_tilename(tile)
    segbits = self.grid.get_tile_segbits_at_tilename(tile)
    self.seen_tile.add(tile)
    db_k = '%s.%s' % (gridinfo.tile_type, feature)
    any_bits = set()
    try:
        for block_type, bit in segbits.feature_to_bits(gridinfo.bits, db_k, address):
            any_bits.add(block_type)
            frame_addr = bit.word_column
            word_addr = bit.word_bit // WORD
            bit_index = bit.word_bit % WORD
            if bit.isset:
                self.frame_set(frame_addr, word_addr, bit_index, line)
            else:
                self.frame_clear(frame_addr, word_addr, bit_index, line)
    except KeyError:
        raise fasm_assembler.FasmLookupError(
            "Segment DB %s, key %s not found from line '%s'" % (gridinfo.tile_type, db_k, line))
    done = self.__dict__.setdefault("_frames_in_use_done", set())
    for block_type in any_bits:
        k = (tile, block_type)
        if k in done:
            continue
        done.add(k)
        bits = gridinfo.bits[block_type]
        self.frames_in_use.update(range(bits.base_address, bits.base_address + bits.frames))


def main():
    script = sys.argv[1]
    fasm_assembler.FasmAssembler.enable_feature = enable_feature
    sys.argv = [script] + sys.argv[2:]
    runpy.run_path(script, run_name="__main__")


if __name__ == "__main__":
    main()
