/*
 * How the target image is laid out on the STM32H743VIT6: code and constants in
 * flash bank 1, data in the AXI SRAM, and the whole of flash bank 2 held back
 * from the image.
 *
 * The part's 2 Mbyte of flash is two banks of 1 Mbyte (reference manual RM0433,
 * "Embedded flash memory"). Erasing a sector stalls reads of the bank the sector
 * is in until the erase ends, which takes up to seconds, so the non-volatile
 * store the hardware seam keeps its records in is sectors of bank 2,
 * and nothing of the image is placed in that bank: the control step and its
 * interrupts keep running from bank 1 while a sector is erased. Bank 2 holds, from
 * its base address 0x08100000, the calibration record in sector 0 (offset 0), the
 * fault log in sectors 1 and 2 (offset 0x20000) and the start log in sectors 3 and
 * 4 (offset 0x60000); the rest is left unused. Each region's bounds are given to
 * the image as __calibration_store_start and _end, __fault_log_start and _end and
 * __start_log_start and _end, and the build-time check
 * firmware/tools/check_store_sector.py holds the linked image to this.
 *
 * The calibration write function is called by nothing in the image: the builder
 * calls it over the debug probe at bring-up, and reads the store's verification
 * state beside it. Both are named here as undefined symbols, so the linker keeps
 * them however much of the image it discards as unreached.
 *
 * Written for this project; the section layout is the usual one for this core
 * and the symbol names are the ones the vendor's start-up code and the C
 * library read.
 */

ENTRY(Reset_Handler)
EXTERN(mains_calibration_write)
EXTERN(hw_calibration_store_state)

MEMORY
{
    FLASH (rx)      : ORIGIN = 0x08000000, LENGTH = 1024K /* bank 1: the image */
    STORE (r)       : ORIGIN = 0x08100000, LENGTH = 128K  /* bank 2, sector 0: the calibration record */
    FAULT_LOG (r)   : ORIGIN = 0x08120000, LENGTH = 256K  /* bank 2, sectors 1 and 2: the fault log */
    START_LOG (r)   : ORIGIN = 0x08160000, LENGTH = 256K  /* bank 2, sectors 3 and 4: the start log */
    DTCMRAM (xrw)   : ORIGIN = 0x20000000, LENGTH = 128K
    RAM_D1 (xrw)    : ORIGIN = 0x24000000, LENGTH = 512K
    RAM_D2 (xrw)    : ORIGIN = 0x30000000, LENGTH = 288K
    RAM_D3 (xrw)    : ORIGIN = 0x38000000, LENGTH = 64K
    ITCMRAM (xrw)   : ORIGIN = 0x00000000, LENGTH = 64K
}

__calibration_store_start = ORIGIN(STORE);
__calibration_store_end = ORIGIN(STORE) + LENGTH(STORE);
__fault_log_start = ORIGIN(FAULT_LOG);
__fault_log_end = ORIGIN(FAULT_LOG) + LENGTH(FAULT_LOG);
__start_log_start = ORIGIN(START_LOG);
__start_log_end = ORIGIN(START_LOG) + LENGTH(START_LOG);

/* The stack starts at the top of the AXI SRAM, and the heap and stack together
 * must fit in what the image leaves of it. */
_estack = ORIGIN(RAM_D1) + LENGTH(RAM_D1);
_Min_Heap_Size = 0x200;
_Min_Stack_Size = 0x400;

SECTIONS
{
    .isr_vector :
    {
        . = ALIGN(4);
        KEEP(*(.isr_vector))
        . = ALIGN(4);
    } >FLASH

    .text :
    {
        . = ALIGN(4);
        *(.text)
        *(.text*)
        *(.glue_7)
        *(.glue_7t)
        *(.eh_frame)
        KEEP(*(.init))
        KEEP(*(.fini))
        . = ALIGN(4);
        _etext = .;
    } >FLASH

    .rodata :
    {
        . = ALIGN(4);
        *(.rodata)
        *(.rodata*)
        . = ALIGN(4);
    } >FLASH

    .ARM.extab : { *(.ARM.extab* .gnu.linkonce.armextab.*) } >FLASH

    .ARM :
    {
        __exidx_start = .;
        *(.ARM.exidx*)
        __exidx_end = .;
    } >FLASH

    .preinit_array :
    {
        PROVIDE_HIDDEN(__preinit_array_start = .);
        KEEP(*(.preinit_array*))
        PROVIDE_HIDDEN(__preinit_array_end = .);
    } >FLASH

    .init_array :
    {
        PROVIDE_HIDDEN(__init_array_start = .);
        KEEP(*(SORT(.init_array.*)))
        KEEP(*(.init_array*))
        PROVIDE_HIDDEN(__init_array_end = .);
    } >FLASH

    .fini_array :
    {
        PROVIDE_HIDDEN(__fini_array_start = .);
        KEEP(*(SORT(.fini_array.*)))
        KEEP(*(.fini_array*))
        PROVIDE_HIDDEN(__fini_array_end = .);
    } >FLASH

    /* Initialised data runs from the AXI SRAM and is loaded from bank 1. */
    _sidata = LOADADDR(.data);
    .data :
    {
        . = ALIGN(4);
        _sdata = .;
        *(.data)
        *(.data*)
        *(.RamFunc)
        *(.RamFunc*)
        . = ALIGN(4);
        _edata = .;
    } >RAM_D1 AT> FLASH

    . = ALIGN(4);
    .bss :
    {
        _sbss = .;
        __bss_start__ = _sbss;
        *(.bss)
        *(.bss*)
        *(COMMON)
        . = ALIGN(4);
        _ebss = .;
        __bss_end__ = _ebss;
    } >RAM_D1

    /* Fails the link when the heap and stack do not fit beside the data. */
    ._user_heap_stack :
    {
        . = ALIGN(8);
        PROVIDE(end = .);
        PROVIDE(_end = .);
        . = . + _Min_Heap_Size;
        . = . + _Min_Stack_Size;
        . = ALIGN(8);
    } >RAM_D1

    /DISCARD/ :
    {
        libc.a ( * )
        libm.a ( * )
        libgcc.a ( * )
    }

    .ARM.attributes 0 : { *(.ARM.attributes) }
}
