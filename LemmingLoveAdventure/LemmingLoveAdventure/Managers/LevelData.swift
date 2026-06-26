import CoreGraphics

enum EnemyType {
    case snake
    case spider
}

struct PlatformData {
    let rect: CGRect
    let hasGrassTop: Bool
    init(_ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, grass: Bool = true) {
        rect = CGRect(x: x, y: y, width: w, height: h)
        hasGrassTop = grass
    }
}

struct EnemyData {
    let type: EnemyType
    let startPosition: CGPoint
    let patrolStart: CGFloat
    let patrolEnd: CGFloat
    let speed: CGFloat
    // For spider: patrolStart/patrolEnd are Y range (anchorY = patrolEnd, dropTo = patrolStart)
}

struct CollectibleData {
    let position: CGPoint
}

struct LevelData {
    let levelIndex: Int
    let worldWidth: CGFloat
    let worldHeight: CGFloat
    let playerStart: CGPoint
    let wifePosition: CGPoint
    let platforms: [PlatformData]
    let enemies: [EnemyData]
    let collectibles: [CollectibleData]

    static func level(_ index: Int) -> LevelData {
        switch index {
        case 1: return level1()
        case 2: return level2()
        default: return level1()
        }
    }

    // MARK: - Level 1: Into the Jungle
    private static func level1() -> LevelData {
        let h: CGFloat = 720
        let platforms: [PlatformData] = [
            // Ground segments (gap at x=800-1050)
            PlatformData(0,    0,   800,  60, grass: true),
            PlatformData(1050, 0,  2450,  60, grass: true),

            // Floating platforms — cluster A
            PlatformData(200,  160, 180, 30),
            PlatformData(420,  240, 150, 30),
            PlatformData(600,  320, 160, 30),

            // Bridge over gap
            PlatformData(820,  200, 200, 30),

            // Cluster B
            PlatformData(1100, 160, 200, 30),
            PlatformData(1350, 280, 160, 30),
            PlatformData(1560, 180, 180, 30),

            // Elevated path
            PlatformData(1800, 300, 220, 30),
            PlatformData(2060, 220, 180, 30),
            PlatformData(2280, 340, 200, 30),

            // Approach to wife
            PlatformData(2550, 160, 160, 30),
            PlatformData(2760, 240, 200, 30),
            PlatformData(3000, 160, 250, 30),

            // Final ground stretch
            PlatformData(3100, 0, 400, 60, grass: true),
        ]

        let enemies: [EnemyData] = [
            // Snakes on ground
            EnemyData(type: .snake, startPosition: CGPoint(x: 300, y: 90),
                      patrolStart: 100, patrolEnd: 700, speed: 80),
            EnemyData(type: .snake, startPosition: CGPoint(x: 1400, y: 90),
                      patrolStart: 1060, patrolEnd: 1800, speed: 90),
            EnemyData(type: .snake, startPosition: CGPoint(x: 2600, y: 90),
                      patrolStart: 2200, patrolEnd: 3090, speed: 100),

            // Spiders hanging mid-air over platforms (anchorY high, drop low)
            EnemyData(type: .spider, startPosition: CGPoint(x: 900, y: 380),
                      patrolStart: 260, patrolEnd: 420, speed: 60),
            EnemyData(type: .spider, startPosition: CGPoint(x: 1680, y: 360),
                      patrolStart: 200, patrolEnd: 360, speed: 70),
        ]

        var flowers: [CollectibleData] = []
        let flowerPositions: [(CGFloat, CGFloat)] = [
            (280, 220), (470, 300), (650, 380), (880, 260),
            (1150, 220), (1400, 340), (1620, 240),
            (1860, 360), (2120, 280), (2600, 220)
        ]
        for p in flowerPositions { flowers.append(CollectibleData(position: CGPoint(x: p.0, y: p.1))) }

        return LevelData(
            levelIndex: 1,
            worldWidth: 3500,
            worldHeight: h,
            playerStart: CGPoint(x: 80, y: 150),
            wifePosition: CGPoint(x: 3380, y: 120),
            platforms: platforms,
            enemies: enemies,
            collectibles: flowers
        )
    }

    // MARK: - Level 2: Deep Jungle
    private static func level2() -> LevelData {
        let h: CGFloat = 720
        let platforms: [PlatformData] = [
            // Ground — multiple gaps
            PlatformData(0,    0,   600,  60, grass: true),
            PlatformData(780,  0,   500,  60, grass: true),
            PlatformData(1450, 0,   600,  60, grass: true),
            PlatformData(2200, 0,   500,  60, grass: true),
            PlatformData(2900, 0,   400,  60, grass: true),
            PlatformData(3500, 0,   500,  60, grass: true),
            PlatformData(4200, 0,   800,  60, grass: true),

            // Floating platforms
            PlatformData(160,  180, 140, 25),
            PlatformData(340,  300, 120, 25),
            PlatformData(520,  200, 120, 25),

            PlatformData(640,  320, 110, 25),
            PlatformData(820,  200, 130, 25),

            PlatformData(1050, 260, 120, 25),
            PlatformData(1230, 360, 100, 25),

            PlatformData(1500, 180, 140, 25),
            PlatformData(1700, 300, 120, 25),
            PlatformData(1900, 200, 130, 25),

            PlatformData(2260, 260, 120, 25),
            PlatformData(2450, 340, 110, 25),

            PlatformData(2960, 200, 130, 25),
            PlatformData(3180, 320, 120, 25),

            PlatformData(3560, 220, 130, 25),
            PlatformData(3780, 340, 120, 25),
            PlatformData(3990, 240, 140, 25),

            PlatformData(4260, 180, 150, 25),
            PlatformData(4500, 300, 120, 25),
        ]

        let enemies: [EnemyData] = [
            EnemyData(type: .snake, startPosition: CGPoint(x: 200, y: 90),
                      patrolStart: 10, patrolEnd: 590, speed: 100),
            EnemyData(type: .snake, startPosition: CGPoint(x: 900, y: 90),
                      patrolStart: 790, patrolEnd: 1270, speed: 110),
            EnemyData(type: .snake, startPosition: CGPoint(x: 1600, y: 90),
                      patrolStart: 1460, patrolEnd: 2190, speed: 120),
            EnemyData(type: .snake, startPosition: CGPoint(x: 2400, y: 90),
                      patrolStart: 2210, patrolEnd: 2890, speed: 110),
            EnemyData(type: .snake, startPosition: CGPoint(x: 4400, y: 90),
                      patrolStart: 4210, patrolEnd: 4990, speed: 130),

            EnemyData(type: .spider, startPosition: CGPoint(x: 680, y: 380),
                      patrolStart: 220, patrolEnd: 380, speed: 80),
            EnemyData(type: .spider, startPosition: CGPoint(x: 1280, y: 400),
                      patrolStart: 240, patrolEnd: 400, speed: 90),
            EnemyData(type: .spider, startPosition: CGPoint(x: 2960, y: 360),
                      patrolStart: 200, patrolEnd: 360, speed: 85),
        ]

        var flowers: [CollectibleData] = []
        let flowerPositions: [(CGFloat, CGFloat)] = [
            (200, 240), (380, 360), (560, 260),
            (870, 260), (1100, 320), (1270, 420),
            (1550, 240), (1750, 360), (1950, 260),
            (2310, 320), (2500, 400),
            (3010, 260), (3230, 380),
            (3610, 280), (4310, 240)
        ]
        for p in flowerPositions { flowers.append(CollectibleData(position: CGPoint(x: p.0, y: p.1))) }

        return LevelData(
            levelIndex: 2,
            worldWidth: 5000,
            worldHeight: h,
            playerStart: CGPoint(x: 80, y: 150),
            wifePosition: CGPoint(x: 4880, y: 120),
            platforms: platforms,
            enemies: enemies,
            collectibles: flowers
        )
    }
}
