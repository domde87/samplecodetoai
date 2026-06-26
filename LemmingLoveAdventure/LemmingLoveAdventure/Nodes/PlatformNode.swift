import SpriteKit

class PlatformNode: SKSpriteNode {
    static let dirtColor  = UIColor(red: 0.45, green: 0.28, blue: 0.10, alpha: 1)
    static let grassColor = UIColor(red: 0.18, green: 0.60, blue: 0.12, alpha: 1)

    private static var cachedTextures: [String: SKTexture] = [:]

    static func make(rect: CGRect, hasGrassTop: Bool) -> PlatformNode {
        let key = "\(Int(rect.width))x\(Int(rect.height))g\(hasGrassTop ? 1 : 0)"
        let tex: SKTexture
        if let cached = cachedTextures[key] {
            tex = cached
        } else {
            tex = makeTexture(size: rect.size, grassTop: hasGrassTop)
            cachedTextures[key] = tex
        }
        let node = PlatformNode(texture: tex, size: rect.size)
        node.position = CGPoint(x: rect.midX, y: rect.midY)
        node.zPosition = 1

        let body = SKPhysicsBody(rectangleOf: rect.size)
        body.isDynamic = false
        body.friction = 0.3
        body.restitution = 0
        body.categoryBitMask    = PhysicsCategories.ground
        body.collisionBitMask   = PhysicsCategories.player | PhysicsCategories.enemy
        body.contactTestBitMask = PhysicsCategories.player
        node.physicsBody = body
        node.name = "platform"
        return node
    }

    private static func makeTexture(size: CGSize, grassTop: Bool) -> SKTexture {
        let renderer = UIGraphicsImageRenderer(size: size)
        let img = renderer.image { ctx in
            let cg = ctx.cgContext
            // dirt body
            cg.setFillColor(dirtColor.cgColor)
            cg.fill(CGRect(origin: .zero, size: size))
            // grass cap
            if grassTop {
                let capH = min(12, size.height * 0.35)
                cg.setFillColor(grassColor.cgColor)
                cg.fill(CGRect(x: 0, y: size.height - capH, width: size.width, height: capH))
            }
        }
        return SKTexture(image: img)
    }
}
