import SpriteKit

class MainMenuScene: SKScene {

    override func didMove(to view: SKView) {
        buildBackground()
        buildUI()
    }

    private func buildBackground() {
        let bg = makeGradientSprite(
            size: size,
            topColor: UIColor(red: 0.10, green: 0.42, blue: 0.20, alpha: 1),
            bottomColor: UIColor(red: 0.60, green: 0.85, blue: 0.40, alpha: 1)
        )
        bg.position = CGPoint(x: size.width / 2, y: size.height / 2)
        bg.zPosition = -10
        addChild(bg)

        // Scattered jungle decorations
        let decorations = ["🌳", "🌴", "🌿", "🍀", "🌱", "🌺", "🍄"]
        for i in 0..<18 {
            let lbl = SKLabelNode(text: decorations[i % decorations.count])
            lbl.fontSize = CGFloat.random(in: 36...72)
            lbl.alpha = CGFloat.random(in: 0.55...0.85)
            lbl.position = CGPoint(
                x: CGFloat.random(in: 40...(size.width - 40)),
                y: CGFloat.random(in: 20...(size.height * 0.55))
            )
            lbl.zPosition = -5
            addChild(lbl)
        }
    }

    private func buildUI() {
        // Title card
        let card = SKShapeNode(rectOf: CGSize(width: 420, height: 110), cornerRadius: 16)
        card.fillColor = UIColor(white: 0, alpha: 0.55)
        card.strokeColor = UIColor(white: 1, alpha: 0.3)
        card.position = CGPoint(x: size.width / 2, y: size.height * 0.72)
        card.zPosition = 10
        addChild(card)

        let title = SKLabelNode(fontNamed: "AvenirNext-Bold")
        title.text = "🐀  Lemming Love Adventure"
        title.fontSize = 28
        title.fontColor = .white
        title.verticalAlignmentMode = .center
        title.position = CGPoint(x: 0, y: 16)
        card.addChild(title)

        let sub = SKLabelNode(fontNamed: "AvenirNext-Medium")
        sub.text = "Help the lemming find his wife 💕"
        sub.fontSize = 16
        sub.fontColor = UIColor(white: 0.9, alpha: 1)
        sub.verticalAlignmentMode = .center
        sub.position = CGPoint(x: 0, y: -20)
        card.addChild(sub)

        // Tap to play
        let tap = SKLabelNode(fontNamed: "AvenirNext-Bold")
        tap.text = "TAP TO PLAY"
        tap.fontSize = 26
        tap.fontColor = .yellow
        tap.position = CGPoint(x: size.width / 2, y: size.height * 0.30)
        tap.zPosition = 10
        tap.run(.repeatForever(.sequence([
            .fadeAlpha(to: 0.15, duration: 0.6),
            .fadeAlpha(to: 1.0,  duration: 0.6)
        ])))
        addChild(tap)

        // Controls hint
        let hint = SKLabelNode(fontNamed: "AvenirNext-Medium")
        hint.text = "⬅ ➡ to move  •  ⬆ to jump  •  🦶 stomp enemies"
        hint.fontSize = 14
        hint.fontColor = UIColor(white: 0.85, alpha: 1)
        hint.position = CGPoint(x: size.width / 2, y: size.height * 0.15)
        hint.zPosition = 10
        addChild(hint)

        // Preview lemming + wife
        let preview = SKLabelNode(text: "🐀 ➡ 💕")
        preview.fontSize = 40
        preview.position = CGPoint(x: size.width / 2, y: size.height * 0.50)
        preview.zPosition = 10
        addChild(preview)
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        let transition = SKTransition.fade(withDuration: 0.5)
        let game = GameScene(level: 1, score: 0, lives: 3)
        game.scaleMode = scaleMode
        view?.presentScene(game, transition: transition)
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
