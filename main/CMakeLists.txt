# ESP-MQTT: built-in "mqtt" on IDF 5.x, managed "espressif__mqtt" on IDF 6.x+
if(IDF_VERSION_MAJOR GREATER_EQUAL 6)
    set(MQTT_COMPONENT espressif__mqtt)
    set(W5500_COMPONENT espressif__w5500)
else()
    set(MQTT_COMPONENT mqtt)
    set(W5500_COMPONENT "")
endif()

set(SRCS "main.cpp" "lora_provision.c" "config_console.c")

# LoRa node: one image, capabilities (mic / rx / bridge) chosen at runtime
if(CONFIG_BATEAR_LORA_NODE)
    list(APPEND SRCS "EspIdfHal.cpp" "node_caps.c" "lora_radio.cpp" "node_rx.cpp" "mesh.c" "power_button.c"
                     "audio_task.c" "audio_processor.c" "harmonic_detector.c" "spectrum_net.c" "battery.c"
                     "oled.c" "mqtt_task.cpp")
endif()

if(CONFIG_BATEAR_ROLE_WIRED_DETECTOR)
    list(APPEND SRCS "audio_task.c" "audio_processor.c" "harmonic_detector.c" "spectrum_net.c" "eth_mqtt_task.cpp" "http_api.cpp"
                     "tf_recorder.c" "manual_capture.c" "ntp_time.c" "support_log.c")
endif()

set(PRIV_DEPS
    esp_driver_i2s
    esp_driver_i2c
    esp_driver_spi
    esp_driver_gpio
    esp_adc
    esp_timer
    esp_wifi
    esp_netif
    esp_event
    esp_eth
    ${MQTT_COMPONENT}
    espressif__esp-dsp
    mbedtls
    nvs_flash
    console
    app_update
    esp_app_format
    esp_http_server
    esp_mm
    # TF recorder deps (Wired Detector). Listed unconditionally because IDF's
    # initial dependency-graph expansion of idf_component_register doesn't
    # have CONFIG_X defined yet. The linker GCs unused symbols when the
    # recorder is disabled / for non-wired roles.
    fatfs sdmmc esp_driver_sdmmc esp_ringbuf vfs
)

if(CONFIG_BATEAR_LORA_NODE)
    list(APPEND PRIV_DEPS jgromes__radiolib)
endif()

if(CONFIG_BATEAR_ROLE_WIRED_DETECTOR AND W5500_COMPONENT)
    list(APPEND PRIV_DEPS ${W5500_COMPONENT})
endif()

idf_component_register(
    SRCS ${SRCS}
    INCLUDE_DIRS "."
    PRIV_REQUIRES ${PRIV_DEPS}
)

# Suppress RadioLib upstream warnings about overloaded virtuals (C++ only)
if(CONFIG_BATEAR_LORA_NODE)
    target_compile_options(${COMPONENT_LIB} PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-Wno-overloaded-virtual>)
endif()

# The network runs about a million multiplications per frame; the debug
# optimisation level used for the rest would make it several times slower.
set_source_files_properties(spectrum_net.c PROPERTIES COMPILE_OPTIONS "-O2;-ffp-contract=fast")
