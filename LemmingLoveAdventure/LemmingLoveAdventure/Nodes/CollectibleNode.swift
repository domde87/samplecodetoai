import SpriteKit

class CollectibleNode: SKNode {
    var isBeingRemoved = false

    override init() {
        super.init()
        setup()
    }
    required init?(coder: NSCoder) { super.init(coder: coder) }

    private func setup() {
        let emoji = SKLabelNode(text: "🌸")
        emoji.fontSize = 28
        emoji.verticalAlignmentMode = .center
        emoji.horizontalAlignmentMode = .center
        emoji.zPosition = 1
        addChild(emoji)

        let hitbox = SKSpriteNode(color: .clear, size: CGSize(width: 28, height: 28))
        hitbox.zPosition = 0
        hitbox.name = "collectible_body"
        let body = SKPhysicsBody(rectangleOf: CGSize(width: 28, height: 28))
        body.isDynamic = false
        body.categoryBitMask    = PhysicsCategories.collectible
        body.collisionBitMask   = PhysicsCategories.none
        body.contactTestBitMask = PhysicsCategories.player
        hitbox.physicsBody = body
        addChild(hitbox)

        // gentle bob
        run(.repeatForever(.sequence([
            .moveBy(x: 0, y: 6, duration: 0.5),
            .moveBy(x: 0, y: -6, duration: 0.5)
        ])))
    }

    func collect() {
        guard !isBeingRemoved else { return }
        isBeingRemoved = true
        physicsBody = nil
        children.forEach { ($0 as? SKSpriteNode)?.physicsBody = nil }
        run(.sequence([
            .group([
                .scale(to: 1.8, duration: 0.15),
                .fadeOut(withDuration: 0.25)
            ]),
            .removeFromParent()
        ]))
    }
}
