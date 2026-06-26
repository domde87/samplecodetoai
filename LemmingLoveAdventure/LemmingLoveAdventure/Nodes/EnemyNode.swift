import SpriteKit

class EnemyNode: SKNode {
    let enemyType: EnemyType
    var isBeingRemoved = false

    private var patrolStart: CGFloat
    private var patrolEnd: CGFloat
    private var speed: CGFloat
    private var movingPositive = true
    private let emojiLabel: SKLabelNode

    init(data: EnemyData) {
        self.enemyType = data.type
        self.patrolStart = data.patrolStart
        self.patrolEnd = data.patrolEnd
        self.speed = data.speed
        self.emojiLabel = SKLabelNode(text: data.type == .snake ? "🐍" : "🕷️")
        super.init()
        setup(data: data)
    }
    required init?(coder: NSCoder) { fatalError() }

    private func setup(data: EnemyData) {
        emojiLabel.fontSize = enemyType == .snake ? 34 : 30
        emojiLabel.verticalAlignmentMode = .center
        emojiLabel.horizontalAlignmentMode = .center
        emojiLabel.zPosition = 2
        addChild(emojiLabel)

        let hitboxSize: CGSize = enemyType == .snake
            ? CGSize(width: 40, height: 22)
            : CGSize(width: 28, height: 28)

        let hitbox = SKSpriteNode(color: .clear, size: hitboxSize)
        hitbox.name = "enemy_body"
        hitbox.zPosition = 1
        let body = SKPhysicsBody(rectangleOf: hitboxSize)
        body.isDynamic = false
        body.categoryBitMask    = PhysicsCategories.enemy
        body.collisionBitMask   = PhysicsCategories.none
        body.contactTestBitMask = PhysicsCategories.player
        hitbox.physicsBody = body
        addChild(hitbox)

        self.position = data.startPosition
        self.zPosition = 3
    }

    func update(deltaTime: CGFloat) {
        guard !isBeingRemoved else { return }

        switch enemyType {
        case .snake:
            updateSnake(dt: deltaTime)
        case .spider:
            updateSpider(dt: deltaTime)
        }
    }

    private func updateSnake(dt: CGFloat) {
        let delta = speed * dt * (movingPositive ? 1 : -1)
        position.x += delta

        if position.x >= patrolEnd {
            position.x = patrolEnd
            movingPositive = false
            emojiLabel.xScale = -1
        } else if position.x <= patrolStart {
            position.x = patrolStart
            movingPositive = true
            emojiLabel.xScale = 1
        }
    }

    private func updateSpider(dt: CGFloat) {
        // patrolEnd = anchorY (top), patrolStart = bottomY
        let delta = speed * dt * (movingPositive ? -1 : 1)
        position.y += delta

        if position.y <= patrolStart {
            position.y = patrolStart
            movingPositive = false
        } else if position.y >= patrolEnd {
            position.y = patrolEnd
            movingPositive = true
        }
    }

    func stomp() {
        isBeingRemoved = true
        // Remove physics immediately
        children.compactMap { $0 as? SKSpriteNode }.forEach { $0.physicsBody = nil }
        run(.sequence([
            .group([
                .scale(to: 0.1, duration: 0.2),
                .fadeOut(withDuration: 0.2)
            ]),
            .removeFromParent()
        ]))
    }
}
