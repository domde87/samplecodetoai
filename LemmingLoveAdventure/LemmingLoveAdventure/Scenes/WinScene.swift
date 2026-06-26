import SpriteKit

class WinScene: SKScene {
    private let level: Int
    private let score: Int
    private let hasNextLevel: Bool

    init(level: Int, score: Int) {
        self.level = level
        self.score = score
        self.hasNextLevel = level < 2
        super.init(size: .zero)
    }
    required init?(coder: NSCoder) { fatalError() }

    override func didMove(to view: SKView) {
        backgroundColor = UIColor(red: 0.05, green: 0.20, blue: 0.08, alpha: 1)
        buildUI()
        spawnCelebration()
    }

    private func buildUI() {
        let cx = size.width / 2
        let cy = size.height / 2

        let heart = SKLabelNode(text: "💕")
        heart.fontSize = 72
        heart.position = CGPoint(x: cx, y: cy + 95)
        addChild(heart)
        heart.run(.repeatForever(.sequence([
            .scale(to: 1.25, duration: 0.4),
            .scale(to: 1.00, duration: 0.4)
        ])))

        let you = SKLabelNode(fontNamed: "AvenirNext-Bold")
        you.text = "YOU FOUND HER!"
        you.fontSize = 38
        you.fontColor = UIColor(red: 1.0, green: 0.85, blue: 0.1, alpha: 1)
        you.position = CGPoint(x: cx, y: cy + 28)
        addChild(you)

        let sub = SKLabelNode(fontNamed: "AvenirNext-Medium")
        sub.text = "Level \(level) complete  •  Score: \(score)"
        sub.fontSize = 20
        sub.fontColor = .white
        sub.position = CGPoint(x: cx, y: cy - 14)
        addChild(sub)

        if hasNextLevel {
            addButton(text: "NEXT LEVEL ➡", position: CGPoint(x: cx - 110, y: cy - 70), name: "next")
        }
        addButton(text: "MENU", position: CGPoint(x: hasNextLevel ? cx + 110 : cx, y: cy - 70), name: "menu")
    }

    private func spawnCelebration() {
        let emojis = ["🌸", "🌺", "💫", "⭐️", "🍀", "🎉"]
        for _ in 0..<20 {
            let lbl = SKLabelNode(text: emojis.randomElement()!)
            lbl.fontSize = CGFloat.random(in: 20...44)
            lbl.position = CGPoint(x: CGFloat.random(in: 0...size.width),
                                   y: CGFloat.random(in: 0...size.height))
            lbl.alpha = 0
            addChild(lbl)
            lbl.run(.sequence([
                .wait(forDuration: Double.random(in: 0...1.5)),
                .group([
                    .fadeIn(withDuration: 0.3),
                    .moveBy(x: CGFloat.random(in: -60...60), y: 80, duration: 1.2)
                ]),
                .fadeOut(withDuration: 0.3),
                .removeFromParent()
            ]))
        }
    }

    private func addButton(text: String, position: CGPoint, name: String) {
        let bg = SKShapeNode(rectOf: CGSize(width: 170, height: 46), cornerRadius: 10)
        bg.fillColor = UIColor(white: 1, alpha: 0.15)
        bg.strokeColor = UIColor(white: 1, alpha: 0.5)
        bg.position = position
        bg.name = name
        addChild(bg)

        let lbl = SKLabelNode(fontNamed: "AvenirNext-Bold")
        lbl.text = text
        lbl.fontSize = 18
        lbl.fontColor = .white
        lbl.verticalAlignmentMode = .center
        lbl.name = name
        bg.addChild(lbl)
    }

    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let touch = touches.first else { return }
        let nodes = self.nodes(at: touch.location(in: self))
        for n in nodes {
            switch n.name {
            case "next":
                let scene = GameScene(level: level + 1, score: score, lives: 3)
                scene.scaleMode = scaleMode
                view?.presentScene(scene, transition: .fade(withDuration: 0.5))
            case "menu":
                let scene = MainMenuScene(size: size)
                scene.scaleMode = scaleMode
                view?.presentScene(scene, transition: .fade(withDuration: 0.5))
            default: break
            }
        }
    }
}
