package com.astartes.voxterminal.data

/** 앱을 켜자마자 재생하는 데모 부팅 시퀀스와 수신 문구. */
object DemoScript {

    val boot = listOf(
        "+++ COGITATOR BOOT +++",
        "RITE OF AWAKENING..OK",
        "MACHINE SPIRIT...CALM",
        "VOX RELAY......ONLINE",
        "AUSPEX ARRAY.....LIVE",
        "NOOSPHERE LINK ESTABLISHED...",
        "AWAITING ORDERS.",
    )

    /** 부팅 뒤 몇 초 간격으로 들어오는 데모 수신. (채널, 발신자, 본문) */
    val transmissions = listOf(
        Triple("VOX", "CMD", "HOLD THE LINE."),
        Triple("VOX", "ASTROPATH", "WARP STORM BUILDING."),
        Triple("AUSPEX", null, "CONTACT 3KM NORTH."),
        Triple("VOX", "MUNITORUM", "RESUPPLY AT 0600."),
        Triple("VOX", "CMD", "NO RETREAT."),
    )
}
