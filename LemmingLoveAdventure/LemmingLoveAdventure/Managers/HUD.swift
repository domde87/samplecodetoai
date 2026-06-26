import SpriteKit

class HUD: SKNode {
    private let livesLabel = SKLabelNode(fontNamed: "AvenirNext-Bold")
    private let scoreLabel = SKLabelNode(fontNamed: "AvenirNext-Bold")
    private let levelLabel = SKLabelNode(fontNamed: "AvenirNext-Bold")
    private var messageLabel: SKLabelNode?

    func setup(screenSize: CGSize, levelIndex: Int) {
        let halfW = screenSize.width / 2
        let halfH = screenSize.height / 2
        let topY = halfH - 36

        livesLabel.fontSize = 22
        livesLabel.horizontalAlignmentMode = .left
        livesLabel.verticalAlignmentMode = .center
        livesLabel.position = CGPoint(x: -halfW + 20, y: topY)
        livesLabel.zPosition = 100
        addChild(livesLabel)

        levelLabel.fontSize = 20
        levelLabel.horizontalAlignmentMode = .center
        levelLabel.verticalAlignmentMode = .center
        levelLabel.position = CGPoint(x: 0, y: topY)
        levelLabel.fontColor = .white
        levelLabel.zPosition = 100
        levelLabel.text = "Level \(levelIndex)"
        addChild(levelLabel)

        scoreLabel.fontSize = 22
        scoreLabel.horizontalAlignmentMode = .right
        scoreLabel.verticalAlignmentMode = .center
        scoreLabel.position = CGPoint(x: halfW - 20, y: topY)
        scoreLabel.zPosition = 100
        addChild(scoreLabel)

        updateLives(3)
        updateScore(0)
    }

    func updateLives(_ count: Int) {
        let full = String(repeating: "❤️", count: max(0, count))
        let empty = String(repeating: "🖤", count: max(0, 3 - count))
        livesLabel.text = full + empty
    }

    func updateScore(_ score: Int) {
        scoreLabel.text = "🌸 \(score)"
    }

    func showMessage(_ text: String, duration: TimeInterval = 1.2) {
        messageLabel?.removeFromParent()
        let lbl = SKLabelNode(fontNamed: "AvenirNext-Bold")
        lbl.text = text
        lbl.fontSize = 28
        lbl.fontColor = .yellow
        lbl.position = .zero
        lbl.zPosition = 110
        lbl.alpha = 0
        addChild(lbl)
        messageLabel = lbl
        lbl.run(.sequence([
            .fadeIn(withDuration: 0.2),
            .wait(forDuration: duration - 0.4),
            .fadeOut(withDuration: 0.2),
            .removeFromParent()
        ]))
    }
}
