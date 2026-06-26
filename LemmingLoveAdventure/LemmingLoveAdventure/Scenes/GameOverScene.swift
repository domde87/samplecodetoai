import SpriteKit

class GameOverScene: SKScene {
    private let score: Int
    private let level: Int

    init(score: Int, level: Int) {
        self.score = score
        self.level = level
        super.init(size: .zero)
    }
    required init?(coder: NSCoder) { fatalError() }

    override func didMove(to view: SKView) {
        backgroundColor = UIColor(red: 0.08, green: 0.05, blue: 0.12, alpha: 1)
        buildUI()
    }

    private func buildUI() {
        let cx = size.width / 2
        let cy = size.height / 2

        let skull = SKLabelNode(text: "💀")
        skull.fontSize = 72
        skull.position = CGPoint(x: cx, y: cy + 100)
        addChild(skull)
        skull.run(.repeatForever(.sequence([
            .rotate(byAngle: 0.15, duration: 0.4),
            .rotate(byAngle: -0.15, duration: 0.4)
        ])))

        let over = SKLabelNode(fontNamed: "AvenirNext-Bold")
        over.text = "GAME OVER"
        over.fontSize = 44
        over.fontColor = UIColor(red: 0.95, green: 0.2, blue: 0.2, alpha: 1)
        over.position = CGPoint(x: cx, y: cy + 28)
        addChild(over)

        let scoreLbl = SKLabelNode(fontNamed: "AvenirNext-Medium")
        scoreLbl.text = "Score: \(score)  •  Level \(level)"
        scoreLbl.fontSize = 20
        scoreLbl.fontColor = .white
        scoreLbl.position = CGPoint(x: cx, y: cy - 14)
        addChild(scoreLbl)

        addButton(text: "TRY AGAIN", position: CGPoint(x: cx - 110, y: cy - 70), name: "retry")
        addButton(text: "MENU",      position: CGPoint(x: cx + 110, y: cy - 70), name: "menu")
    }

    private func addButton(text: String, position: CGPoint, name: String) {
        let bg = SKShapeNode(rectOf: CGSize(width: 160, height: 46), cornerRadius: 10)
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
        let pt = touch.location(in: self)
        let nodes = self.nodes(at: pt)
        for n in nodes {
            switch n.name {
            case "retry":
                let scene = GameScene(level: 1, score: 0, lives: 3)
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
