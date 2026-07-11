foo = [0, [1, 2]]

match foo:
    case [a, (b, c) as bar]:
        print(a, b, c, bar)