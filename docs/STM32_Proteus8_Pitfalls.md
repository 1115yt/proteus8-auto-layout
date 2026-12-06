# Proteus 8.13 + STM32F103C8 实战避坑指南

在实际用 Proteus 8.13 仿真 `STM32F103C8T6`（ARMCLANG / Keil MDK）时，总结出以下 7 条高频模型缺陷与已验证绕过方案，建议用 `#define SIM_PROTEUS_MODE 1` 宏与实物代码一键隔离：

| # | 模块 | Proteus 8.13 模型缺陷 / 现象 | 稳定解法 |
| :-: | :--- | :--- | :--- |
| 1 | **隐藏电源网** | 未绑定隐藏引脚时外设或模拟模块异常 | 电源网配置：`+3.3V` 绑 `VDD/VDDA`，`+5V` 绑 `VCC`，`GND` 绑 `VSS/VSSA` |
| 2 | **`microlib` `sprintf`** | `_printf_core` / `__aeabi_uldivmod` 在 Proteus M3 模拟器下必触发 `HardFault` | 自写纯 32 位 `Mini_Snprintf` + 整数定点格式化，并在 `HardFault_Handler` 打印 `PC/LR/CFSR/HFSR` |
| 3 | **布尔翻转 `CLZ(0)`** | `armclang -O1` 把 `x = !x` 编成 `CLZ + LSRS`，Proteus 对 `CLZ(0)` 返回错误导致 `0→1` 失效 | 所有状态翻转一律写成 `x ^= 1U`（生成 `EORS` 指令） |
| 4 | **独立按键 `IPU`** | `GPIO_Mode_IPU` 无法拉高悬空网络，按键永远读 `0` | 仿真改 `GPIO_Mode_IPD` + 按键接 `+3.3V`（高有效）+ 40ms 消抖与 300ms 冷却 |
| 5 | **高级定时器 PWM** | `TIM1_CH1` 复用 PWM 驱动 L298 易失灵，且接近满占空比时锁死为 `0V` | 仿真改 `PA8` 普通推挽 + `SysTick` 2ms 步进**一阶 Sigma-Delta 调制**（0~100% 全程 0.1% 线性） |
| 6 | **正交编码器测速** | `TIM3` 硬件正交编码器模式在 Proteus 中计数恒为 `0` | 仿真改 `PA6/PA7` 双边沿 `EXTI` 四倍频 + 500ms 滑动窗口 + EMA 滤波 |
| 7 | **ADC / DS18B20 / OLED** | ① `ADC_StartCalibration` 永不清零锁死 ADC；② 1-Wire 易被中断打断产生单 bit 毛刺；③ `OLED12864I2C` 在 3.3V STM32 下锁死 SPI 模式并拉满 CPU 100% | ① 跳过校准 + 零值保护；② 1-Wire 采样加微秒级 `__disable_irq()` 临界区 + **Dallas CRC-8** 校验；③ 仿真改用原生 `LM041L` 4-bit 并口 LCD，实物保留 I2C OLED |

## 推荐调试工作流
1. **纯英文固定 HEX 路径**：编译脚本（如 `build.ps1`）每次编译后自动把 `.hex` 复制到纯英文路径（避免 Proteus 中文路径加载异常），仿真中只需“停止 → 重新运行”秒级热更新。
2. **Virtual Terminal 状态探针**：`USART1 (115200 bps)` 每 250ms 打印一行状态帧 + 按键事件 + 故障告警，配合 `fromelf -c / -s` 反汇编实现黑盒精准排错。
