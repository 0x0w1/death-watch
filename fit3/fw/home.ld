/* Death Watch firmware loader: linked at the start of the free flash of R390XXU0AZA3 (zeros from 0x2c3a0524 to 0x2c3af920; scripts/build_fit3_fw.py checks it).
 * The hooks and the trampolines are kept even though nothing in this image calls them: the patched stock functions jump to them. */
MEMORY { FLASH (rx) : ORIGIN = 0x2c3a0524, LENGTH = 0xF3FC }
SECTIONS {
  .text : { KEEP(*(.text.entry)) KEEP(*(.text.hook.*)) . = ALIGN(4); KEEP(*(.dw_tramp)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4); } > FLASH
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.note*) *(.ARM.attributes) }
}
ASSERT(SIZEOF(.text) > 0, "empty loader")
