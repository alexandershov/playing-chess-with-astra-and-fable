import asyncio


async def amain():
    print("hello!")


def main():
    asyncio.run(amain())


if __name__ == '__main__':
    main()