extends RefCounted

const ROOMS := [
	{
		"title": "坠钟洞",
		"goal": "把向导带回 B4",
		"tiles": ["########", "#..##..#", "#..##..#", "#..~...#", "#...=..#", "#......#", "########", "########"],
		"hero": Vector2i(1, 3),
		"ally": Vector2i(1, 5),
		"exit": Vector2i(1, 3),
		"item": Vector2i(5, 3),
		"item_name": "向导",
		"rescue": true,
		"optional_weapon": Vector2i(6, 3),
		"enemies": [{"name": "守门兽", "kind": "sentinel", "pos": Vector2i(4, 5), "hp": 7}],
		"crumbling": Vector2i(4, 4),
		"tip": "守门兽会在第 2 轮结束时撞塌 E5。",
		"win": "向导活着走出了坠钟洞。",
	},
	{
		"title": "空壳林",
		"goal": "把记忆骨片带回 B5",
		"tiles": ["########", "#......#", "#......#", "#..#...#", "#......#", "#...~..#", "#......#", "########"],
		"hero": Vector2i(1, 4),
		"ally": Vector2i(2, 5),
		"exit": Vector2i(1, 4),
		"item": Vector2i(5, 2),
		"item_name": "记忆骨片",
		"rescue": false,
		"enemy_exit": Vector2i(6, 1),
		"enemies": [
			{"name": "拖骨虫", "kind": "looter", "pos": Vector2i(6, 3), "hp": 4},
			{"name": "守窝兽", "kind": "sentinel", "pos": Vector2i(5, 5), "hp": 5},
		],
		"tip": "拖骨虫捡到骨片后会从 G2 逃走。",
		"win": "你赶在拖骨虫之前带回了记忆骨片。",
	},
]
