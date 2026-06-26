import SpriteKit

class LemmingNode: SKNode {
    var isGrounded = false
    private(set) var isFacingRight = true
    private let emojiLabel: SKLabelNode
    private let hitboxNode: SKSpriteNode

    static let hitboxSize = CGSize(width: 32, height: 36)
    static let walkSpeed: CGFloat = 200
    static let jumpImpulse: CGFloat = 480

    override init() {
        emojiLabel = SKLabelNode(text: "🐀")
        hitboxNode = SKSpriteNode(color: .clear, size: LemmingNode.hitboxSize)
        super.init()
        setup()
    }
    required init?(coder: NSCoder) { fatalError() }

    private func setup() {
        emojiLabel.fontSize = 38
        emojiLabel.verticalAlignmentMode = .center
        emojiLabel.horizontalAlignmentMode = .center
        emojiLabel.zPosition = 2
        addChild(emojiLabel)

        hitboxNode.name = "player_body"
        hitboxNode.zPosition = 1

        let body = SKPhysicsBody(rectangleOf: LemmingNode.hitboxSize)
        body.allowsRotation = false
        body.restitution = 0
        body.friction = 0.1
        body.linearDamping = 0
        body.categoryBitMask    = PhysicsCategories.player
        body.collisionBitMask   = PhysicsCategories.ground
        body.contactTestBitMask = PhysicsCategories.enemy | PhysicsCategories.collectible
                                | PhysicsCategories.goal  | PhysicsCategories.danger
        hitboxNode.physicsBody = body
        addChild(hitboxNode)
    }

    var physicsBody: SKPhysicsBody? {
        get { hitboxNode.physicsBody }
        set { hitboxNode.physicsBody = newValue }
    }

    func faceRight() {
        guard !isFacingRight else { return }
        isFacingRight = true
        emojiLabel.xScale = 1
    }

    func faceLeft() {
        guard isFacingRight else { return }
        isFacingRight = false
        emojiLabel.xScale = -1
    }

    func jump() {
        hitboxNode.physicsBody?.applyImpulse(CGVector(dx: 0, dy: LemmingNode.jumpImpulse))
        isGrounded = false
        // squash & stretch
        emojiLabel.removeAllActions()
        emojiLabel.run(.sequence([
            .scaleX(to: 0.8, y: 1.4, duration: 0.08),
            .scaleX(to: 1.0, y: 1.0, duration: 0.12)
        ]))
    }

    func bounceAfterStomp() {
        hitboxNode.physicsBody?.applyImpulse(CGVector(dx: 0, dy: LemmingNode.jumpImpulse * 0.65))
    }

    func playWalkAnimation() {
        guard emojiLabel.action(forKey: "walk") == nil else { return }
        emojiLabel.run(.repeatForever(.sequence([
            .scaleX(to: 1.0, y: 0.92, duration: 0.12),
            .scaleX(to: 1.0, y: 1.00, duration: 0.12)
        ])), withKey: "walk")
    }

    func stopWalkAnimation() {
        emojiLabel.removeAction(forKey: "walk")
        emojiLabel.run(.scale(to: 1.0, duration: 0.05))
    }

    func playDeathAnimation(completion: @escaping () -> Void) {
        hitboxNode.physicsBody = nil
        removeAllActions()
        run(.sequence([
            .group([
                .rotate(byAngle: .pi * 2, duration: 0.4),
                .sequence([
                    .moveBy(x: 0, y: 60, duration: 0.2),
                    .moveBy(x: 0, y: -120, duration: 0.3)
                ])
            ]),
            .fadeOut(withDuration: 0.25),
            .run(completion)
        ]))
    }
}
