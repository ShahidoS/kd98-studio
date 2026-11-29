    .syntax unified
    .thumb

    @ Three 16-bit entry branches, used by the patch builder.
    b.n receive_report
    b.n compose_column
    b.n revision_reply

receive_report:
    ldr r1, [r0]
    ldr r2, report_tag
    cmp r1, r2
    beq check_version
    b.n legacy_report
check_version:
    ldrb r1, [r0, #4]
    cmp r1, #1
    beq custom_report
    b.n legacy_report
custom_report:
    push {r3, r4, r5, r6, r7, lr}
    mov r4, r0
    @ MRS r7, PRIMASK / CPSID i (Thumb instructions on Cortex-M).
    .hword 0xf3ef, 0x8710, 0xb672
    bl STOCK_CHECK
    cmp r0, #0
    beq ignore_report
    ldr r5, state_address
    ldrh r3, [r4, #8]
    mov r0, r4
    adds r0, #10
    movs r1, #54
    movs r2, #0
sum_payload:
    ldrb r6, [r0]
    adds r2, r2, r6
    adds r0, #1
    subs r1, #1
    bne sum_payload
    cmp r2, r3
    bne ignore_report
    ldrb r6, [r4, #5]
    cmp r6, #6
    bhi not_page
    b accept_page
not_page:
    cmp r6, #131
    beq accept_edge
    cmp r3, #0
    bne ignore_report
    cmp r6, #128
    beq begin_frame
    cmp r6, #129
    beq commit_frame
    cmp r6, #132
    beq disable_edge_only
    cmp r6, #130
    bne ignore_report
    movs r1, #1
    str r1, [r5, #4]       @ Queue disable for column zero.
    movs r1, #0
    str r1, [r5, #8]
disable_edge_only:
    ldr r0, edge_state
    movs r1, #1
    str r1, [r0, #4]
    b ignore_report

accept_edge:
    mov r0, r4
    adds r0, #46              @ bytes 36..53 are reserved
    movs r1, #18
edge_padding:
    ldrb r2, [r0]
    cmp r2, #0
    bne ignore_report
    adds r0, #1
    subs r1, #1
    bne edge_padding
    ldr r5, edge_state
    mov r0, r5
    adds r0, #12
    ldr r1, [r5]
    cmp r0, r1
    bne edge_buffer
    adds r0, #36
edge_buffer:
    mov r3, r0
    adds r4, #10
    movs r1, #36
copy_edge:
    ldrb r2, [r4]
    strb r2, [r0]
    adds r4, #1
    adds r0, #1
    subs r1, #1
    bne copy_edge
    str r3, [r5, #4]
    b ignore_report

begin_frame:
    ldr r1, [r5, #4]       @ A queued frame already owns the second buffer.
    cmp r1, #0
    bne ignore_report
    mov r0, r5
    adds r0, #16
    ldr r1, [r5]
    cmp r1, r0
    bne have_buffer
    adds r0, #190
    adds r0, #190        @ Distinct 380-byte buffer, including alignment.
have_buffer:
    str r0, [r5, #8]
    ldrb r0, [r4, #6]
    strb r0, [r5, #12]
    movs r0, #0
    strb r0, [r5, #13]
    b ignore_report

commit_frame:
    ldr r0, [r5, #8]
    cmp r0, #0
    beq ignore_report
    ldrb r1, [r4, #6]
    ldrb r2, [r5, #12]
    cmp r1, r2
    bne ignore_report
    ldrb r1, [r5, #13]
    cmp r1, #127
    bne ignore_report
    str r0, [r5, #4]
    movs r0, #0
    str r0, [r5, #8]
    b ignore_report

accept_page:
    ldr r0, [r5, #8]
    cmp r0, #0
    beq ignore_report
    ldrb r1, [r4, #6]
    ldrb r2, [r5, #12]
    cmp r1, r2
    bne ignore_report
    movs r1, #54
    muls r1, r6, r1
    adds r0, r0, r1
    adds r4, #10
    movs r1, #54
copy_page:
    ldrb r2, [r4]
    strb r2, [r0]
    adds r4, #1
    adds r0, #1
    subs r1, #1
    bne copy_page
    movs r1, #1
    lsls r1, r6
    ldrb r0, [r5, #13]
    orrs r0, r1
    strb r0, [r5, #13]

ignore_report:
    @ MSR PRIMASK, r7. Returning zero consumes this report in stock code.
    .hword 0xf387, 0x8810
    movs r0, #0
    pop {r3, r4, r5, r6, r7, pc}
legacy_report:
    ldr r1, stock_check_thumb
    bx r1

revision_reply:
    push {r4, lr}
    bl STOCK_REVISION
    ldr r0, reply_address
    ldr r1, edge_signature
    str r1, [r0, #12]
    pop {r4, pc}

compose_column:
    push {r4, r5, r6, r7, lr}
    sub sp, #4
    mov r4, r0
    bl STOCK_PWM
    cmp r4, #21
    bhs return_column
    @ Preserve the calling context's interrupt mask during publication/mix.
    .hword 0xf3ef, 0x8710, 0xb672
    bl compose_edge
    ldr r3, state_address
    cmp r4, #0
    bne get_active
    ldr r0, [r3, #4]
    cmp r0, #0
    beq get_active
    movs r1, #0
    str r1, [r3, #4]
    cmp r0, #1
    bne publish_frame
    mov r0, r1
publish_frame:
    str r0, [r3]
get_active:
    ldr r5, [r3]
    cmp r5, #0
    beq restore_interrupts
    ldr r0, configuration
    ldrb r1, [r0, #26]
    cmp r1, #8
    beq reactive
    cmp r1, #19
    bne restore_interrupts
reactive:
    ldr r2, stock_led_state
    ldrb r2, [r2, #7]
    cmp r2, #0
    bne restore_interrupts
    ldrb r2, [r0]
    lsls r2, r2, #1
    adds r2, r2, r0
    ldrb r2, [r2, #10]
    movs r3, #16
    tst r2, r3
    bne restore_interrupts
    adds r0, #96
    ldrb r2, [r0, r1]
    cmp r2, #4
    bls brightness_ready
    movs r2, #4
brightness_ready:
    str r2, [sp]
    cmp r2, #0
    beq restore_interrupts
    movs r0, #18
    muls r0, r4, r0
    adds r5, r5, r0
    adr r0, populated_rows
    ldrb r4, [r0, r4]
    adr r6, pwm_offsets
next_row:
    cmp r4, #0
    beq restore_interrupts
    lsrs r4, r4, #1
    bcc skip_row
    bl mix_red
    bl mix_channel
    bl mix_channel
    b next_row
skip_row:
    adds r5, #3
    adds r6, #3
    b next_row
restore_interrupts:
    .hword 0xf387, 0x8810
return_column:
    add sp, #4
    pop {r4, r5, r6, r7, pc}

compose_edge:
    ldr r3, edge_state
    cmp r4, #0
    bne active_edge
    ldr r0, [r3, #4]
    cmp r0, #0
    beq edge_tick
    movs r1, #0
    str r1, [r3, #4]
    cmp r0, #1
    beq expire_edge
    str r0, [r3]
    ldr r0, edge_timeout
    str r0, [r3, #8]
    b active_edge
edge_tick:
    ldr r0, [r3, #8]
    cmp r0, #0
    beq active_edge
    subs r0, #1
    str r0, [r3, #8]
    bne active_edge
expire_edge:
    movs r0, #0
    str r0, [r3]
    str r0, [r3, #8]
active_edge:
    ldr r0, [r3]
    cmp r0, #0
    beq edge_return
    adr r1, edge_columns
    ldrb r1, [r1, r4]
    cmp r1, #12
    bhs edge_return
    lsls r2, r1, #1
    adds r1, r2, r1
    adds r0, r0, r1
    ldr r1, pwm_address
    ldrb r2, [r0]
    lsrs r2, #1
    lsls r3, r2, #8
    orrs r2, r3
    strh r2, [r1, #10]
    ldrb r2, [r0, #1]
    lsls r3, r2, #8
    orrs r2, r3
    strh r2, [r1, #14]
    ldrb r2, [r0, #2]
    lsls r3, r2, #8
    orrs r2, r3
    strh r2, [r1, #18]
edge_return:
    bx lr

mix_red:
    movs r0, #127        @ Stock halves red before building PWM.
    b mix_with_limit
mix_channel:
    movs r0, #255
mix_with_limit:
    mov r12, r0
    ldrb r0, [r5]
    ldr r1, [sp]
    muls r0, r1, r0
    lsrs r0, r0, #2
    mov r1, r12
    cmp r1, #127
    bne add_background
    lsrs r0, r0, #1
add_background:
    ldrb r1, [r6]
    ldr r2, pwm_address
    ldrb r3, [r2, r1]
    adds r0, r0, r3
    mov r3, r12
    cmp r0, r3
    bls store_channel
    mov r0, r3
store_channel:
    lsls r3, r0, #8
    orrs r0, r3
    strh r0, [r2, r1]
    adds r5, #1
    adds r6, #1
    bx lr

    .align 2
report_tag:        .word 0x4247520f
stock_check_thumb:.word STOCK_CHECK_THUMB
state_address:     .word PATCH_STATE
configuration:     .word 0x00020400
stock_led_state:   .word 0x00020358
pwm_address:       .word 0x0002039c
edge_state:        .word EDGE_STATE
reply_address:     .word 0x00021210
edge_signature:    .word 0x31474445    @ EDG1
edge_timeout:      .word 2048
edge_columns:      .byte EDGE_INDICES
    .align 2
populated_rows:    .byte STOCK_ROW_MASKS
    .align 2
pwm_offsets:
    .byte 0x3c, 0x38, 0x34,  0x30, 0x2c, 0x28
    .byte 0x24, 0x20, 0x1c,  0x18, 0x14, 0x10
    .byte 0x0c, 0x08, 0x04,  0x00, 0x06, 0x02
