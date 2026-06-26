import Foundation

struct PhysicsCategories {
    static let none:        UInt32 = 0
    static let ground:      UInt32 = 0b000001   // 1
    static let player:      UInt32 = 0b000010   // 2
    static let enemy:       UInt32 = 0b000100   // 4
    static let collectible: UInt32 = 0b001000   // 8
    static let goal:        UInt32 = 0b010000   // 16
    static let danger:      UInt32 = 0b100000   // 32
}
