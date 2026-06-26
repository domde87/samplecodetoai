import SpriteKit
import GameplayKit

enum GameState {
    case playing, dying, transitioning
}

class GameScene: SKScene, SKPhysicsContactDelegate {

    // MARK: - State
    private let levelIndex: Int
    private var score: Int
    private var lives: Int
    private var gameState: GameState = .playing
    private var lastUpdateTime: TimeInterval = 0

    // MARK: - Nodes
    private var lemming: LemmingNode!
    private var enemies: [EnemyNode] = []
    private var collectibles: [CollectibleNode] = []
    private var cameraNode: SKCameraNode!
    private var hud: HUD!
    private var worldNode: SKNode!
    private var farParallax: SKNode!
    private var nearParallax: SKNode!

    // MARK: - Input
    private var isPressingLeft  = false
    private var isPressingRight = false
    private var isPressingJump  = false
    private var touchButtonMap: [UITouch: String] = [:]

    // MARK: - Level
    private var levelData: LevelData!
    private var levelWidth: CGFloat = 3500
    private var levelHeight: CGFloat = 720

    // MARK: - Init
    init(level: Int, score: Int, lives: Int) {
        self.levelIndex = level
        self.score = score
        self.lives = lives
        super.init(size: .zero)
    }
    required init?(coder: NSCoder) { fatalError() }

    // MARK: - Scene Lifecycle
    override func didMove(to view: SKView) {
        levelData = LevelData.level(levelIndex)
        levelWidth = levelData.worldWidth
        levelHeight = levelData.worldHeight

        physicsWorld.gravity = CGVector(dx: 0, dy: -20)
        physicsWorld.contactDelegate = self

        setupBackground()
        setupWorld()
        setupCamera()
        setupControls()
    }

    // MARK: - Background
    private func setupBackground() {
        let top    = UIColor(red: 0.20, green: 0.55, blue: 0.90, alpha: 1)
        let bottom = UIColor(red: 0.45, green: 0.75, blue: 0.35, alpha: 1)
        let bgSprite = makeGradientSprite(size: CGSize(width: levelWidth, height: levelHeight),
                                          topColor: top, bottomColor: bottom)
        bgSprite.position = CGPoint(x: levelWidth / 2, y: levelHeight / 2)
        bgSprite.zPosition = -20
        addChild(bgSprite)

        // Parallax far layer
        farParallax = SKNode()
        farParallax.zPosition = -15
        addChild(farParallax)

        let farTrees = ["🌳", "🌴"]
        for i in 0..<40 {
            let lbl = SKLabelNode(text: farTrees[i % 2])
            lbl.fontSize = CGFloat.random(in: 55...80)
            lbl.alpha = 0.6
            lbl.position = CGPoint(x: CGFloat(i) * (levelWidth / 38),
                                   y: levelHeight * 0.22 + CGFloat.random(in: -20...20))
            farParallax.addChild(lbl)
        }

        // Parallax near layer
        nearParallax = SKNode()
        nearParallax.zPosition = -10
        addChild(nearParallax)

        let nearItems = ["🌿", "🍀", "🌱"]
        for i in 0..<50 {
            let lbl = SKLabelNode(text: nearItems[i % 3])
            lbl.fontSize = CGFloat.random(in: 30...55)
            lbl.alpha = 0.75
            lbl.position = CGPoint(x: CGFloat(i) * (levelWidth / 48),
                                   y: levelHeight * 0.11 + CGFloat.random(in: -15...15))
            nearParallax.addChild(lbl)
        }

        // Ground decorations
        let deco = ["🍄", "🌺", "🌻"]
        for i in 0..<25 {
            let lbl = SKLabelNode(text: deco[i % 3])
            lbl.fontSize = 22
            lbl.alpha = 0.8
            lbl.position = CGPoint(x: CGFloat(i) * (levelWidth / 24) + 30, y: 75)
            lbl.zPosition = -1
            addChild(lbl)
        }
    }

    // MARK: - World
    private func setupWorld() {
        worldNode = SKNode()
        worldNode.zPosition = 0
        addChild(worldNode)

        // Danger zone (fall detection)
        let danger = SKSpriteNode(color: .clear, size: CGSize(width: levelWidth, height: 20))
        danger.position = CGPoint(x: levelWidth / 2, y: -80)
        danger.name = "danger_body"
        let dangerBody = SKPhysicsBody(rectangleOf: danger.size)
        dangerBody.isDynamic = false
        dangerBody.categoryBitMask    = PhysicsCategories.danger
        dangerBody.collisionBitMask   = PhysicsCategories.none
        dangerBody.contactTestBitMask = PhysicsCategories.player
        danger.physicsBody = dangerBody
        worldNode.addChild(danger)

        // Platforms
        for pd in levelData.platforms {
            let platform = PlatformNode.make(rect: pd.rect, hasGrassTop: pd.hasGrassTop)
            worldNode.addChild(platform)
        }

        // Collectibles
        for cd in levelData.collectibles {
            let c = CollectibleNode()
            c.position = cd.position
            c.zPosition = 3
            worldNode.addChild(c)
            collectibles.append(c)
        }

        // Wife
        let wife = WifeNode()
        wife.position = levelData.wifePosition
        wife.zPosition = 3
        worldNode.addChild(wife)

        // Enemies
        for ed in levelData.enemies {
            let enemy = EnemyNode(data: ed)
            worldNode.addChild(enemy)
            enemies.append(enemy)
        }

        // Lemming
        lemming = LemmingNode()
        lemming.position = levelData.playerStart
        lemming.zPosition = 5
        worldNode.addChild(lemming)
    }

    // MARK: - Camera
    private func setupCamera() {
        cameraNode = SKCameraNode()
        cameraNode.position = CGPoint(x: size.width / 2, y: levelHeight / 2)
        addChild(cameraNode)
        camera = cameraNode

        hud = HUD()
        hud.setup(screenSize: size, levelIndex: levelIndex)
        cameraNode.addChild(hud)
    }

    // MARK: - Controls
    private func setupControls() {
        let halfW = size.width / 2
        let halfH = size.height / 2
        let btnY: CGFloat = -halfH + 55

        let buttons: [(name: String, label: String, x: CGFloat)] = [
            ("btn_left",  "◀", -halfW + 55),
            ("btn_right", "▶", -halfW + 125),
            ("btn_jump",  "▲",  halfW - 65)
        ]

        for btn in buttons {
            let circle = SKShapeNode(circleOfRadius: btn.name == "btn_jump" ? 40 : 34)
            circle.fillColor   = UIColor(white: 1, alpha: 0.22)
            circle.strokeColor = UIColor(white: 1, alpha: 0.60)
            circle.lineWidth = 2
            circle.position = CGPoint(x: btn.x, y: btnY)
            circle.zPosition = 50
            circle.name = btn.name

            let lbl = SKLabelNode(text: btn.label)
            lbl.fontSize = 22
            lbl.fontColor = UIColor(white: 1, alpha: 0.9)
            lbl.verticalAlignmentMode = .center
            lbl.horizontalAlignmentMode = .center
            lbl.name = btn.name
            circle.addChild(lbl)

            cameraNode.addChild(circle)
        }
    }

    // MARK: - Touch Input
    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        for touch in touches {
            let pt = touch.location(in: cameraNode)
            for node in cameraNode.nodes(at: pt) {
                switch node.name {
                case "btn_left":
                    isPressingLeft = true
                    touchButtonMap[touch] = "btn_left"
                case "btn_right":
                    isPressingRight = true
                    touchButtonMap[touch] = "btn_right"
                case "btn_jump":
                    isPressingJump = true
                    touchButtonMap[touch] = "btn_jump"
                default: break
                }
            }
        }
    }

    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        releaseButtons(touches)
    }

    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        releaseButtons(touches)
    }

    private func releaseButtons(_ touches: Set<UITouch>) {
        for touch in touches {
            switch touchButtonMap[touch] {
            case "btn_left":  isPressingLeft  = false
            case "btn_right": isPressingRight = false
            case "btn_jump":  isPressingJump  = false
            default: break
            }
            touchButtonMap.removeValue(forKey: touch)
        }
    }

    // MARK: - Game Loop
    override func update(_ currentTime: TimeInterval) {
        let deltaTime: CGFloat = lastUpdateTime == 0
            ? 0
            : CGFloat(min(currentTime - lastUpdateTime, 1.0 / 30.0))
        lastUpdateTime = currentTime

        guard gameState == .playing else { return }

        // Deferred removal
        let deadEnemies = enemies.filter { $0.isBeingRemoved }
        deadEnemies.forEach { $0.removeFromParent() }
        enemies.removeAll { $0.isBeingRemoved }

        let deadCollectibles = collectibles.filter { $0.isBeingRemoved }
        deadCollectibles.forEach { /* already removes itself via action */ _ = $0 }
        collectibles.removeAll { $0.isBeingRemoved }

        // Player input
        applyPlayerInput()

        // Enemy AI
        for enemy in enemies { enemy.update(deltaTime: deltaTime) }

        // Camera follow
        updateCamera()

        // Parallax
        updateParallax()

        // Fallback fall detection
        if lemming.position.y < -150 { handlePlayerDeath() }
    }

    private func applyPlayerInput() {
        guard let body = lemming.physicsBody else { return }

        if isPressingLeft {
            body.velocity.dx = -LemmingNode.walkSpeed
            lemming.faceLeft()
            lemming.playWalkAnimation()
        } else if isPressingRight {
            body.velocity.dx = LemmingNode.walkSpeed
            lemming.faceRight()
            lemming.playWalkAnimation()
        } else {
            body.velocity.dx = 0
            lemming.stopWalkAnimation()
        }

        if isPressingJump && lemming.isGrounded {
            lemming.jump()
            isPressingJump = false
        }
    }

    private func updateCamera() {
        let halfW = size.width / 2
        let targetX = lemming.position.x
        let clampedX = max(halfW, min(levelWidth - halfW, targetX))
        cameraNode.position = CGPoint(x: clampedX, y: levelHeight / 2)
    }

    private func updateParallax() {
        let camX = cameraNode.position.x
        farParallax.position.x  = camX * 0.20
        nearParallax.position.x = camX * 0.50
    }

    // MARK: - Physics Contact
    func didBegin(_ contact: SKPhysicsContact) {
        guard gameState == .playing else { return }

        let maskA = contact.bodyA.categoryBitMask
        let maskB = contact.bodyB.categoryBitMask
        let combined = maskA | maskB

        switch combined {
        case PhysicsCategories.player | PhysicsCategories.enemy:
            handlePlayerEnemyContact(contact)

        case PhysicsCategories.player | PhysicsCategories.collectible:
            if let collectibleNode = node(from: contact, category: PhysicsCategories.collectible) as? CollectibleNode {
                collectibleNode.collect()
                score += 10
                hud.updateScore(score)
                hud.showMessage("+10 🌸")
            }

        case PhysicsCategories.player | PhysicsCategories.goal:
            handleWin()

        case PhysicsCategories.player | PhysicsCategories.danger:
            handlePlayerDeath()

        case PhysicsCategories.player | PhysicsCategories.ground:
            // Mark grounded when contact normal says ground is below
            if contact.contactNormal.dy > 0.5 || contact.contactNormal.dy < -0.5 {
                lemming.isGrounded = true
            }

        default: break
        }
    }

    func didEnd(_ contact: SKPhysicsContact) {
        let combined = contact.bodyA.categoryBitMask | contact.bodyB.categoryBitMask
        if combined == (PhysicsCategories.player | PhysicsCategories.ground) {
            // Only clear grounded if not touching any other ground — simplified: rely on velocity check
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.05) { [weak self] in
                guard let self = self, let body = self.lemming.physicsBody else { return }
                if abs(body.velocity.dy) > 5 { self.lemming.isGrounded = false }
            }
        }
    }

    private func handlePlayerEnemyContact(_ contact: SKPhysicsContact) {
        guard let enemyNode = node(from: contact, category: PhysicsCategories.enemy) as? EnemyNode,
              !enemyNode.isBeingRemoved else { return }

        // Stomp check: contact normal pointing upward means player is above enemy
        let normal = contact.contactNormal
        let isStompFromAbove = normal.dy < -0.5
            || (lemming.position.y - enemyNode.position.y > 20)

        if isStompFromAbove {
            enemyNode.stomp()
            score += 50
            hud.updateScore(score)
            hud.showMessage("+50 👊")
            lemming.bounceAfterStomp()
        } else {
            handlePlayerDeath()
        }
    }

    // MARK: - Death & Win
    private func handlePlayerDeath() {
        guard gameState == .playing else { return }
        gameState = .dying
        isPressingLeft = false
        isPressingRight = false
        isPressingJump = false

        lives -= 1
        hud.updateLives(lives)

        lemming.playDeathAnimation { [weak self] in
            guard let self = self else { return }
            if self.lives <= 0 {
                self.gameState = .transitioning
                let scene = GameOverScene(score: self.score, level: self.levelIndex)
                scene.scaleMode = self.scaleMode
                scene.size = self.size
                self.view?.presentScene(scene, transition: .fade(withDuration: 0.6))
            } else {
                self.respawnPlayer()
            }
        }
    }

    private func respawnPlayer() {
        lemming.alpha = 1
        lemming.removeAllActions()
        lemming.setScale(1)
        lemming.position = levelData.playerStart
        lemming.physicsBody = nil

        // Rebuild physics body
        let body = SKPhysicsBody(rectangleOf: LemmingNode.hitboxSize)
        body.allowsRotation = false
        body.restitution = 0
        body.friction = 0.1
        body.linearDamping = 0
        body.categoryBitMask    = PhysicsCategories.player
        body.collisionBitMask   = PhysicsCategories.ground
        body.contactTestBitMask = PhysicsCategories.enemy | PhysicsCategories.collectible
                                | PhysicsCategories.goal  | PhysicsCategories.danger
        lemming.physicsBody = body
        lemming.isGrounded = false

        // Brief invincibility blink
        lemming.run(.sequence([
            .repeat(.sequence([
                .fadeAlpha(to: 0.2, duration: 0.12),
                .fadeAlpha(to: 1.0, duration: 0.12)
            ]), count: 6),
            .run { [weak self] in self?.gameState = .playing }
        ]))
    }

    private func handleWin() {
        guard gameState == .playing else { return }
        gameState = .transitioning
        score += 100
        hud.updateScore(score)
        hud.showMessage("YOU FOUND HER! 💕")

        run(.sequence([
            .wait(forDuration: 1.8),
            .run { [weak self] in
                guard let self = self else { return }
                let scene = WinScene(level: self.levelIndex, score: self.score)
                scene.scaleMode = self.scaleMode
                scene.size = self.size
                self.view?.presentScene(scene, transition: .fade(withDuration: 0.6))
            }
        ]))
    }

    // MARK: - Helpers
    private func node(from contact: SKPhysicsContact, category: UInt32) -> SKNode? {
        if contact.bodyA.categoryBitMask == category {
            return contact.bodyA.node?.parent ?? contact.bodyA.node
        } else if contact.bodyB.categoryBitMask == category {
            return contact.bodyB.node?.parent ?? contact.bodyB.node
        }
        return nil
    }

    private func makeGradientSprite(size: CGSize, topColor: UIColor, bottomColor: UIColor) -> SKSpriteNode {
        let renderer = UIGraphicsImageRenderer(size: size)
        let img = renderer.image { ctx in
            let cg = ctx.cgContext
            let colors = [topColor.cgColor, bottomColor.cgColor] as CFArray
            let space = CGColorSpaceCreateDeviceRGB()
            if let grad = CGGradient(colorsSpace: space, colors: colors, locations: [0, 1]) {
                cg.drawLinearGradient(grad,
                    start: CGPoint(x: 0, y: size.height),
                    end: CGPoint(x: 0, y: 0),
                    options: [])
            }
        }
        return SKSpriteNode(texture: SKTexture(image: img), size: size)
    }
}
