import SpriteKit

class WifeNode: SKNode {
    override init() {
        super.init()
        setup()
    }
    required init?(coder: NSCoder) { super.init(coder: coder) }

    private func setup() {
        // Sign / background
        let sign = SKShapeNode(rectOf: CGSize(width: 56, height: 56), cornerRadius: 8)
        sign.fillColor = UIColor(red: 1.0, green: 0.8, blue: 0.85, alpha: 0.9)
        sign.strokeColor = UIColor(red: 0.9, green: 0.3, blue: 0.5, alpha: 1)
        sign.lineWidth = 2
        sign.zPosition = 0
        addChild(sign)

        let emoji = SKLabelNode(text: "💕")
        emoji.fontSize = 36
        emoji.verticalAlignmentMode = .center
        emoji.horizontalAlignmentMode = .center
        emoji.zPosition = 1
        addChild(emoji)

        // "GOAL" label beneath
        let lbl = SKLabelNode(fontNamed: "AvenirNext-Bold")
        lbl.text = "GOAL!"
        lbl.fontSize = 13
        lbl.fontColor = UIColor(red: 0.85, green: 0.1, blue: 0.4, alpha: 1)
        lbl.verticalAlignmentMode = .top
        lbl.horizontalAlignmentMode = .center
        lbl.position = CGPoint(x: 0, y: -32)
        lbl.zPosition = 1
        addChild(lbl)

        // Sensor physics body
        let hitbox = SKSpriteNode(color: .clear, size: CGSize(width: 60, height: 60))
        hitbox.name = "goal_body"
        let body = SKPhysicsBody(rectangleOf: CGSize(width: 60, height: 60))
        body.isDynamic = false
        body.categoryBitMask    = PhysicsCategories.goal
        body.collisionBitMask   = PhysicsCategories.none
        body.contactTestBitMask = PhysicsCategories.player
        hitbox.physicsBody = body
        addChild(hitbox)

        // Bob animation
        run(.repeatForever(.sequence([
            .moveBy(x: 0, y: 8, duration: 0.6),
            .moveBy(x: 0, y: -8, duration: 0.6)
        ])))
    }
}
